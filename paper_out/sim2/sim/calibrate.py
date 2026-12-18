"""Calibrate the virtual clock: how many clock reads one real second of search costs.

For each bot we run it in *real-clock* mode (production behaviour), single
process, on positions taken from real bot games, and count the clock reads its
search makes between its first and last read (the budgeted window). One virtual
second is then that many reads, so each bot's budget (1.0 s; Danger 1.5 s)
matches what it achieves in real time on this machine, but is a fixed amount of
work: deterministic and independent of machine load.

**Phase buckets.** The cost of one search node changes during a game. Danger,
for example, adds a path search to its evaluation once a searched position
reaches 35 stones. So the rate is calibrated per band of stones on the board
(the root position's ``moves_played``; one band per stone count). The wrapper picks the band's rate
before each move. The step still depends only on the position, so games stay
reproducible.

Then every position is replayed in virtual mode to report how often the
virtual-clock move equals the real-clock move, and how long it took (fidelity).

Usage:  python -m sim.calibrate [--bots py5_medium,...] [--per-bucket 4] [--runs DIR ...]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import platform
import random
import statistics
import time
from pathlib import Path

from . import vclock
from .bots import BOT_TABLE, make_bot
from .conditions import BOARD_MODE, CONDITIONS
from .loader import load
from .paths import CALIBRATION_FILE, RESULTS_DIR

BUDGET = {"danger": 1.5}  # seconds; every other bot uses 1.0
BUCKET_WIDTH = {5: 1, 6: 1, 7: 1}  # one band per stone count
PRIMARY_BOTS = ["py5_medium", "py5_hard", "rust6_normal", "rust6_machine_god", "rust7_hard", "rust7_danger"]


def buckets_for(board):
    w = BUCKET_WIDTH[board]
    cells = board * board
    return [(lo, min(lo + w - 1, cells - 1)) for lo in range(0, cells, w)]


def _parse(seq):
    return [(int(cell[1:]) - 1, ord(cell[0]) - 65) for cell in seq.split()] if seq else []


def positions_from_runs(prod, board, run_dirs, per_bucket, seed=0):
    """Positions (board, player to move, moves_played) from finished games in run CSVs.

    Uses conditions without a blocked centre. Positions where the side to move has
    an immediate win or must block are kept: the bot then returns before searching,
    and those samples are simply not used for the rate.
    """
    pool = {b: [] for b in buckets_for(board)}
    for d in run_dirs:
        for path in sorted(Path(d).glob("*.csv")):
            cid = path.name.split("_")[0]
            cond = CONDITIONS.get(cid)
            if cond is None or cond.board != board or cond.block:
                continue
            with open(path, newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    moves = _parse(row["move_sequence"])
                    movers = row["x_movers"].split()
                    grid = [[None] * board for _ in range(board)]
                    for ply, ((r, c), who) in enumerate(zip(moves, movers)):
                        player = "P1" if who == "1" else "P2"
                        for (lo, hi), lst in pool.items():
                            if lo <= ply <= hi:
                                lst.append(([list(x) for x in grid], player, ply))
                        grid[r][c] = player
    rng = random.Random(f"calibration-{board}-{seed}")
    out = []
    for key in sorted(pool):
        lst = pool[key]
        out += rng.sample(lst, min(per_bucket, len(lst)))
    return out


def sample_random_positions(prod, board, per_bucket, seed=0):
    """Fallback when no run CSVs exist: random play to each bucket's midpoint."""
    rng = random.Random(f"calibration-random-{board}-{seed}")
    out = []
    for lo, hi in buckets_for(board):
        cnt = (lo + hi) // 2
        made = tries = 0
        while made < per_bucket and tries < 2000:
            tries += 1
            eng = prod.engine_mod.GameEngine(board_mode=BOARD_MODE[board])
            eng.suppress_center_opening = True
            ok = True
            for _ in range(cnt):
                empties = [(r, c) for r in range(board) for c in range(board) if eng.board[r][c] is None]
                eng.deploy(*rng.choice(empties))
                if eng.winner:
                    ok = False
                    break
            if ok:
                out.append(([list(r) for r in eng.board], eng.current_player, eng.moves_played))
                made += 1
    return out


def _active(prod, board):
    return {5: prod.patterns5.PATTERN_NAMES_5, 6: prod.patterns6.PATTERN_NAMES_6,
            7: prod.patterns7.PATTERN_NAMES_7}[board]


def _counter(clock):
    return vclock.PY_CLOCK if clock == "python" else vclock.QPC


def _rate(samples, budget):
    bound = [s for s in samples if s["window"] >= 0.6 * budget and s["calls"] > 1]
    used = bound if len(bound) >= 2 else [s for s in samples if s["calls"] > 1 and s["window"] > 0]
    if not used:
        return None, 0
    return sum(s["calls"] for s in used) / sum(s["window"] for s in used), len(bound)


MIN_BOUND = 2  # budget-bound samples a band needs before its own rate is used


def _band_rate(samples, budget):
    """Lower quartile of the per-position read rates of the band's budget-bound
    searches. Positions with the same stone count still differ in cost by up to
    about 2x; the lower quartile keeps expensive positions near the production
    cutoff (protecting the 5 s move limit) at the price of slightly less search
    on cheap ones. Returns (rate or None, n_bound, median rate or None)."""
    bound = [s for s in samples if s["window"] >= 0.6 * budget and s["calls"] > 1]
    if len(bound) < MIN_BOUND:
        return None, len(bound), None
    per = sorted(s["calls"] / s["window"] for s in bound)
    q1 = statistics.quantiles(per, n=4, method="inclusive")[0]
    return q1, len(bound), statistics.median(per)


def bucket_entry(lo, hi, rate, n_bound, n_samples, median=None):
    """A band's own rate is used only if at least MIN_BOUND of its searches hit
    the budget. Otherwise its searches finish early anyway, the measured rate
    is noisy (millisecond windows), and the bot falls back to the overall rate."""
    return {"lo": lo, "hi": hi,
            "calls_per_sec": round(rate, 1) if rate and n_bound >= MIN_BOUND else None,
            "median_calls_per_sec": round(median, 1) if median else None,
            "samples": n_samples, "budget_bound": n_bound}


def calibrate_bot(prod, key, per_bucket, run_dirs):
    board, strength, _engine, clock = BOT_TABLE[key]
    budget = BUDGET.get(strength, 1.0)
    positions = positions_from_runs(prod, board, run_dirs, per_bucket) if run_dirs else []
    source = "bot games: " + ", ".join(Path(d).name for d in run_dirs) if positions else "random play"
    if not positions:
        positions = sample_random_positions(prod, board, per_bucket)
    bot = make_bot(prod, key, _active(prod, board), None, real_clock=True)
    ctr = _counter(clock)
    samples = []
    for b, player, mp in positions:
        ctr.reset_counters()
        t0 = time.perf_counter()
        mv = bot.choose(b, player, mp)
        secs = time.perf_counter() - t0
        # The budget covers the window between the bot's first and last clock
        # read; work before it (board conversion, the Python bots' 1-ply
        # win/block scan) is outside the budget, so it is excluded here.
        window = (ctr.last_t - ctr.first_t) if ctr.calls > 1 else 0.0
        samples.append({"mp": mp, "calls": ctr.calls, "secs": secs, "window": window,
                        "move": list(mv) if mv else None})
    overall, n_bound = _rate(samples, budget)
    buckets = []
    for lo, hi in buckets_for(board):
        inb = [s for s in samples if lo <= s["mp"] <= hi]
        rate, nb, med = _band_rate(inb, budget)
        buckets.append(bucket_entry(lo, hi, rate, nb, len(inb), med))

    entry = {"calls_per_sec": round(overall, 1), "buckets": buckets}
    calib = {"bots": {key: entry}}
    vbot = make_bot(prod, key, _active(prod, board), calib)
    agree = 0
    vsecs = []
    for (b, player, mp), s in zip(positions, samples):
        t0 = time.perf_counter()
        mv = vbot.choose(b, player, mp)
        vsecs.append(time.perf_counter() - t0)
        s["vsecs"] = vsecs[-1]
        agree += (list(mv) if mv else None) == s["move"]
    vclock.set_real()
    for bk in buckets:
        inb = [s for s in samples if bk["lo"] <= s["mp"] <= bk["hi"]]
        bk["real_max_move_s"] = round(max((s["secs"] for s in inb), default=0.0), 3)
        bk["virtual_max_move_s"] = round(max((s["vsecs"] for s in inb), default=0.0), 3)
    entry.update({
        "board": board, "strength": strength, "clock": clock, "budget_s": budget,
        "positions": len(positions), "position_source": source, "budget_bound_positions": n_bound,
        "real_median_move_s": round(statistics.median(s["secs"] for s in samples), 3),
        "virtual_median_move_s": round(statistics.median(vsecs), 3),
        "real_max_move_s": round(max(s["secs"] for s in samples), 3),
        "virtual_max_move_s": round(max(vsecs), 3),
        "virtual_vs_real_same_move": f"{agree}/{len(positions)}",
    })
    return entry


def latest_runs():
    """Default position source: the newest K=4 pilot and the newest timing sample."""
    out = []
    for pattern in ("run_*_k4", "run_*_timing"):
        found = sorted((RESULTS_DIR / "pilot").glob(pattern)) + sorted((RESULTS_DIR / "pilot" / "superseded").glob(pattern))
        if found:
            out.append(str(sorted(found, key=lambda p: p.name)[-1]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bots", default=",".join(PRIMARY_BOTS))
    ap.add_argument("--per-bucket", type=int, default=4, help="positions per phase band (stone count)")
    ap.add_argument("--runs", nargs="*", default=None, help="run folders to take positions from")
    ap.add_argument("--out", default=str(CALIBRATION_FILE))
    args = ap.parse_args(argv)
    prod = load()
    run_dirs = args.runs if args.runs is not None else latest_runs()
    keys = [k for k in args.bots.split(",") if k]
    existing = {}
    try:
        with open(args.out, encoding="utf-8") as fh:
            existing = json.load(fh).get("bots", {})
    except FileNotFoundError:
        pass
    results = dict(existing)
    print(f"positions from: {run_dirs or 'random play'}", flush=True)
    for key in keys:
        if BOT_TABLE[key][2] == "rust" and prod.rust is None:
            print(f"skip {key}: rust unavailable")
            continue
        print(f"calibrating {key} ...", flush=True)
        results[key] = calibrate_bot(prod, key, args.per_bucket, run_dirs)
        r = results[key]
        print(f"    overall {r['calls_per_sec']}/s  same move {r['virtual_vs_real_same_move']}  "
              f"median real/virtual {r['real_median_move_s']}/{r['virtual_median_move_s']} s  "
              f"max real/virtual {r['real_max_move_s']}/{r['virtual_max_move_s']} s", flush=True)
        for bk in r["buckets"]:
            print(f"      stones {bk['lo']:>2}-{bk['hi']:<2} rate {bk['calls_per_sec']}  n={bk['samples']} "
                  f"bound={bk['budget_bound']}  max real/virtual {bk['real_max_move_s']}/{bk['virtual_max_move_s']} s",
                  flush=True)
    out = {
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "version": 2,
        "machine": {"platform": platform.platform(), "processor": platform.processor(),
                    "python": platform.python_version()},
        "qpc_frequency": vclock.qpc_frequency(),
        "dll_sha256": prod.dll_sha256,
        "note": "calls_per_sec = clock reads per real second of budgeted search, single process, unloaded, "
                "per phase bucket of stones on the board (root moves_played). Virtual budget = production "
                "budget (s) x the bucket's calls_per_sec reads. Python fallback bots (py6_*, py7_*) keep a "
                "single version-1 rate: they are only used if the Rust engine is unavailable.",
        "bots": results,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
