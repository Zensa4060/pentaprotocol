"""Run bot-vs-bot games in parallel, resumably (spec sections 5-7).

Examples (run from research/):
  .venv/Scripts/python.exe -m sim.runner pilot --k 4               # 100 games x the spec's 8 conditions, lower strength
  .venv/Scripts/python.exe -m sim.runner full --k 4                 # design v2: 2,500 games x 10 conditions x 2 strengths
                                                                    # (+ B5/B7-PEN on centre-first seeds only)
  .venv/Scripts/python.exe -m sim.runner full --resume results/raw/run_20261218T150000

* One task = one game; tasks go to a ``multiprocessing`` pool (spawn).
* Results are appended to one CSV per condition and strength as games finish
  (flushed per row, fsynced per batch). Re-running with ``--resume <run dir>``
  skips game_ids already present, after dropping a torn last line.
* A new run never reuses a folder: it gets ``run_<timestamp>``.
* The CLI runs at BELOW_NORMAL priority (main process and workers; ``--priority``) and
  tracks energy / CO2 with CodeCarbon into results/carbon/emissions.csv (``--no-carbon``
  to skip). Neither changes a game (virtual clocks); see sim/footprint.py.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import multiprocessing as mp
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from . import footprint
from .conditions import (CONDITIONS, FULL_CONDITION_IDS, FULL_SUBSETS, MASTER_SEED, PILOT_CONDITION_IDS,
                         game_seed, in_subset, resolve_strength)
from .game import ALL_FIELDS, MOVE_TIME_LIMIT_S, REAL_GUARD_S, GameTask, play_game
from .v3 import census_size
from .paths import CALIBRATION_FILE, REPO_ROOT, RESULTS_DIR

# ---------------------------------------------------------------- workers

_W: dict = {}


def _init_worker(use_rust: bool, calibration: dict, random_bot: bool, priority: str | None = None,
                 high_qos: bool = False) -> None:
    from .loader import load

    footprint.set_priority(priority)  # Windows children inherit BELOW_NORMAL anyway; set it explicitly
    if high_qos:
        footprint.set_high_qos()

    _W["prod"] = load(use_rust=use_rust)
    _W["calibration"] = calibration
    _W["random_bot"] = random_bot


GUARD_PREFIX = "real-time guard"


def _play_once(task: GameTask) -> dict:
    try:
        return play_game(_W["prod"], task, _W["calibration"], random_bot=_W["random_bot"])
    except Exception as exc:  # never lose the game id: record it as an error row
        row = {f: "" for f in ALL_FIELDS}
        row.update(game_id=task.game_id, condition_id=task.condition_id, strength=task.strength,
                   seed=task.seed, random_opening_k=task.k, first_player="P1", result="error",
                   x_error=f"{type(exc).__name__}: {exc}")
        return row


def _run_task(task: GameTask) -> dict:
    """Play one game. If a move took longer than the real-time guard (for example because the
    machine slept during it), play the game once more: the bots run on virtual clocks, so the
    replay is the same game, and only a game that trips the guard twice is recorded as an error."""
    row = _play_once(task)
    first_error = str(row.get("x_error", "")) if row.get("result") == "error" else ""
    if first_error.startswith(GUARD_PREFIX):
        row = _play_once(task)
        row["_retried"] = first_error
    row["_out_file"] = task.out_file
    return row


# ---------------------------------------------------------------- CSV / resume


def csv_name(cid: str, strength: str) -> str:
    return f"{cid}_{strength}.csv"


def repair_and_read(path: Path) -> dict[int, dict]:
    """Drop a torn final line (no trailing newline) and return rows by game_id."""
    if not path.exists() or path.stat().st_size == 0:
        return {}
    data = path.read_bytes()
    if not data.endswith(b"\n"):
        cut = data.rfind(b"\n") + 1
        with open(path, "r+b") as fh:
            fh.truncate(cut)
        data = data[:cut]
    rows: dict[int, dict] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                gid = int(row["game_id"])
            except (KeyError, TypeError, ValueError):
                continue
            if row.get("result") in (None, "") or None in row:
                continue
            rows.setdefault(gid, row)  # first complete row wins; duplicates are ignored
    return rows


class Writers:
    def __init__(self) -> None:
        self.handles: dict[str, tuple] = {}

    def write(self, path: str, row: dict) -> None:
        if path not in self.handles:
            new = not os.path.exists(path) or os.path.getsize(path) == 0
            fh = open(path, "a", newline="", encoding="utf-8")
            w = csv.DictWriter(fh, fieldnames=ALL_FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            self.handles[path] = (fh, w)
        fh, w = self.handles[path]
        w.writerow(row)
        fh.flush()

    def sync(self) -> None:
        for fh, _w in self.handles.values():
            fh.flush()
            os.fsync(fh.fileno())

    def close(self) -> None:
        for fh, _w in self.handles.values():
            fh.close()
        self.handles.clear()


# ---------------------------------------------------------------- run metadata


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except Exception:
        return "unknown"


def machine_info() -> dict:
    info = {"platform": platform.platform(), "processor": platform.processor(),
            "python": sys.version.split()[0], "cpu_count": os.cpu_count()}
    try:
        import numpy, pandas, scipy, statsmodels  # noqa: E401
        info["packages"] = {m.__name__: m.__version__ for m in (numpy, pandas, scipy, statsmodels)}
    except Exception:
        pass
    return info


def log_line(text: str, run_log: Path) -> None:
    run_log.parent.mkdir(parents=True, exist_ok=True)
    with open(run_log, "a", encoding="utf-8") as fh:
        fh.write(text.rstrip("\n") + "\n")


# ---------------------------------------------------------------- plan + run


def build_tasks(run_dir: Path, conditions, levels, games, k, master, budget_scale, start=0, subsets=None):
    """One task per game. ``subsets`` maps a condition to a seed filter (e.g. ``centre_first``):
    that condition is played only on the seeds the filter selects."""
    subsets = subsets or {}
    tasks = []
    # Design v3: a real run (500+ games) always plays the whole census of replies.
    top = max([games] + [census_size(c) or 0 for c in conditions]) if games >= 500 else games
    for i in range(start, start + top):
        for cid in conditions:
            board = CONDITIONS[cid].board
            size = census_size(cid)
            if i >= start + (games if size is None or games < 500 else size) or (size is not None and i >= size):
                continue
            if not in_subset(subsets.get(cid), board, game_seed(board, i, master)):
                continue
            for level in levels:
                strength = resolve_strength(board, level)
                tasks.append(GameTask(
                    game_id=i, condition_id=cid, strength=strength,
                    seed=game_seed(board, i, master), k=k, budget_scale=budget_scale,
                    out_file=str(run_dir / csv_name(cid, strength)),
                ))
    return tasks


def run(run_dir: Path, tasks: list[GameTask], workers: int, batch_size: int, use_rust: bool,
        calibration: dict, random_bot: bool = False, run_log: Path | None = None,
        limit: int | None = None, quiet: bool = False, priority: str | None = None,
        carbon_dir: Path | None = None, stay_awake: bool = False, high_qos: bool = False) -> Counter:
    """Execute the tasks not yet present in their CSVs. Returns a Counter of results.

    priority: None leaves it alone; else main process (restored at the end) and workers.
    carbon_dir: if given, CodeCarbon tracks this session into <carbon_dir>/emissions.csv.
    stay_awake: block Windows idle sleep while the run is going.
    high_qos: opt the main process and workers out of Windows power throttling (EcoQoS)."""
    done: dict[str, set[int]] = {}
    for path in sorted({t.out_file for t in tasks}):
        done[path] = set(repair_and_read(Path(path)))
    todo = [t for t in tasks if t.game_id not in done[t.out_file]]
    if limit is not None:
        todo = todo[:limit]
    counts: Counter = Counter()
    skipped = len(tasks) - len([t for t in tasks if t.game_id not in done[t.out_file]])
    if run_log:
        log_line(f"[{dt.datetime.now().isoformat(timespec='seconds')}] {run_dir.name}: {len(tasks)} tasks, "
                 f"{skipped} already done, {len(todo)} to run, workers={workers}, batch={batch_size}", run_log)
    if not todo:
        return counts

    def note(msg):
        if run_log:
            log_line(f"[{dt.datetime.now().isoformat(timespec='seconds')}] {run_dir.name}: {msg}", run_log)

    old_priority = footprint.current_priority()
    if priority is not None:
        note(f"priority {footprint.set_priority(priority)}; workers {priority}")
    if stay_awake:
        note(footprint.keep_awake())
    if high_qos:
        note(f"{footprint.set_high_qos()} for the main process and workers")
    carbon = footprint.EmissionsLog(carbon_dir, run_dir.name) if carbon_dir is not None else None
    if carbon is not None:
        note(carbon.start())
    writers = Writers()
    t0 = time.time()
    ctx = mp.get_context("spawn")
    finished = 0
    try:
        with ctx.Pool(workers, initializer=_init_worker,
                      initargs=(use_rust, calibration, random_bot, priority, high_qos)) as pool:
            for b in range(0, len(todo), batch_size):
                batch = todo[b:b + batch_size]
                for row in pool.imap_unordered(_run_task, batch, chunksize=1):
                    out = row.pop("_out_file")
                    retried = row.pop("_retried", None)
                    if retried is not None:
                        note(f"game {row['game_id']} {row['condition_id']} {row['strength']}: {retried}; "
                             f"played again -> {row['result']}")
                    writers.write(out, row)
                    counts[row["result"]] += 1
                    finished += 1
                    if row["result"] == "error" and run_log:
                        log_line(f"  ERROR {row['condition_id']} {row['strength']} game {row['game_id']}: "
                                 f"{row.get('x_error', '')}", run_log)
                writers.sync()
                if carbon is not None:
                    carbon.flush()
                if not quiet:
                    el = time.time() - t0
                    rate = finished / el if el else 0
                    eta = (len(todo) - finished) / rate if rate else 0
                    print(f"  {finished}/{len(todo)} games  {el / 60:.1f} min elapsed  "
                          f"~{eta / 60:.1f} min left  {dict(counts)}", flush=True)
    finally:
        writers.close()
        if finished < len(todo):
            note(f"stopped after {finished} of {len(todo)} games in {(time.time() - t0) / 60:.1f} min "
                 f"(interrupted): {dict(counts)}")
        if carbon is not None:
            note(carbon.stop())
        if priority is not None and old_priority is not None:
            footprint.set_priority(footprint.priority_name(old_priority))
        if stay_awake:
            footprint.allow_sleep()
    note(f"finished {finished} games in {(time.time() - t0) / 60:.1f} min: {dict(counts)}")
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["pilot", "full", "timing"],
                    help="pilot: 100 games, lower strength; full: 2,500 games; timing: small timing sample")
    ap.add_argument("--games", type=int, help="games per condition per strength (default 100 pilot / 2500 full)")
    ap.add_argument("--strength", default=None, choices=["lower", "higher", "both"],
                    help="default: lower for pilot, both for full")
    ap.add_argument("--conditions", default=None,
                    help="comma-separated condition ids (default: the spec's 8 for pilot/timing; design v2 for full)")
    ap.add_argument("--k", type=int, default=2, help="random opening plies (spec default 2)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--batch-size", type=int, default=96)
    ap.add_argument("--master-seed", type=int, default=MASTER_SEED)
    ap.add_argument("--resume", type=str, default=None, help="existing run folder to continue")
    ap.add_argument("--out-root", type=str, default=None, help="parent folder for a new run")
    ap.add_argument("--python-only", action="store_true", help="force the Python fallback bots")
    ap.add_argument("--tag", default="", help="suffix for the run folder name")
    ap.add_argument("--priority", default="below_normal", choices=list(footprint.PRIORITIES),
                    help="CPU priority of the main process and workers (default below_normal)")
    ap.add_argument("--no-carbon", action="store_true", help="do not track energy / CO2 with CodeCarbon")
    ap.add_argument("--allow-throttling", action="store_true",
                    help="let Windows power-throttle the run (EcoQoS: slow compact cores, quieter)")
    ap.add_argument("--calibration-from", default=None,
                    help="use the calibration frozen in this run folder's run_meta.json (for runs that are "
                         "compared with that run, e.g. the K check)")
    args = ap.parse_args(argv)

    with open(CALIBRATION_FILE, encoding="utf-8") as fh:
        calibration = json.load(fh)
    if args.calibration_from:
        calibration = json.loads((Path(args.calibration_from) / "run_meta.json").read_text(encoding="utf-8"))[
            "calibration"]

    if args.resume:
        run_dir = Path(args.resume).resolve()
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        games, k, master = meta["games"], meta["k"], meta["master_seed"]
        conditions, levels = meta["conditions"], meta["levels"]
        subsets = meta.get("subsets", {})
        calibration = meta["calibration"]
        use_rust = meta["use_rust"]
    else:
        games = args.games or {"pilot": 100, "full": 2500, "timing": 12}[args.mode]
        k, master = args.k, args.master_seed
        if args.conditions:
            conditions, subsets = [c for c in args.conditions.split(",") if c], {}
        elif args.mode == "full":
            conditions, subsets = list(FULL_CONDITION_IDS), dict(FULL_SUBSETS)
        else:
            conditions, subsets = list(PILOT_CONDITION_IDS), {}
        unknown = [c for c in conditions if c not in CONDITIONS]
        if unknown:
            raise SystemExit(f"unknown condition(s): {unknown}")
        strength = args.strength or {"pilot": "lower", "full": "both", "timing": "higher"}[args.mode]
        levels = ["lower", "higher"] if strength == "both" else [strength]
        use_rust = not args.python_only
        root = Path(args.out_root) if args.out_root else (
            RESULTS_DIR / ("pilot" if args.mode in ("pilot", "timing") else "raw"))
        stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
        run_dir = (root / f"run_{stamp}{('_' + args.tag) if args.tag else ''}").resolve()
        run_dir.mkdir(parents=True, exist_ok=False)

    from .loader import load

    prod = load(use_rust=use_rust)
    engine_note = "rust (prebuilt penta_engine.dll)" if prod.rust is not None else f"python fallback ({prod.rust_error})"
    meta = {
        "mode": args.mode, "games": games, "k": k, "master_seed": master,
        "conditions": conditions, "subsets": subsets, "levels": levels, "use_rust": use_rust,
        "engine_6x6_7x7": engine_note, "dll_sha256": prod.dll_sha256,
        "git_commit": git_commit(), "machine": machine_info(), "calibration": calibration,
        "workers": args.workers, "batch_size": args.batch_size,
        "move_limit": {"virtual_s": MOVE_TIME_LIMIT_S, "real_guard_s": REAL_GUARD_S,
                       "note": "per-move limit on the bot's virtual clock -> bot_timeout; "
                               "real-time guard -> error"},
        "created": dt.datetime.now().isoformat(timespec="seconds"),
    }
    meta_path = run_dir / "run_meta.json"
    if not meta_path.exists():
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    run_log = RESULTS_DIR / "run_log.txt"
    log_line(f"=== {dt.datetime.now().isoformat(timespec='seconds')} start {args.mode} -> "
             f"{run_dir.relative_to(RESULTS_DIR.parent) if run_dir.is_relative_to(RESULTS_DIR.parent) else run_dir}",
             run_log)
    log_line(f"    machine={json.dumps(meta['machine'])}", run_log)
    log_line(f"    engine 6x6/7x7: {engine_note}; dll sha256={prod.dll_sha256}; git={meta['git_commit']}", run_log)
    log_line(f"    games={games} k={k} master_seed={master} levels={levels} conditions={conditions} subsets={subsets}", run_log)

    tasks = build_tasks(run_dir, conditions, levels, games, k, master, 1.0, subsets=subsets)
    print(f"run folder: {run_dir}\nengine for 6x6/7x7: {engine_note}\n{len(tasks)} games planned", flush=True)
    counts = run(run_dir, tasks, args.workers, args.batch_size, use_rust, calibration, run_log=run_log,
                 priority=args.priority, carbon_dir=None if args.no_carbon else RESULTS_DIR / "carbon",
                 stay_awake=True, high_qos=not args.allow_throttling)
    log_line(f"=== {dt.datetime.now().isoformat(timespec='seconds')} end {args.mode}: {dict(counts)}", run_log)
    print(f"done: {dict(counts)}")


if __name__ == "__main__":
    main()
