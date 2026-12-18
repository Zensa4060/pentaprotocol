"""Replay a run's ``bot_timeout`` games in ONE process, with nothing else running.

The bots run on a virtual clock, so the search work per move does not depend on load,
but the 5 s move limit is measured in real time. This script answers: did a game time
out because of its positions, or because 12 workers were sharing the CPU?

Each timed-out game is rebuilt from the run's frozen ``run_meta.json`` (same seed,
same calibration) and played again with a generous move limit. The replay must repeat
the original moves up to the point where the original stopped; that is checked.
Output: ``<run_dir>/timeout_replay.json`` (the run's CSVs are not touched).

Usage:  python -m sim.replay_timeouts <run_dir> [--limit 120]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd

from .game import play_game
from .runner import build_tasks


def _moves(seq) -> list[str]:
    return str(seq or "").replace(",", " ").split()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--limit", type=float, default=120.0,
                    help="move limit for the replay (s), on both the virtual clock and the real-time guard")
    args = ap.parse_args(argv)

    run_dir = Path(args.run_dir).resolve()
    meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    frames = [pd.read_csv(p, dtype={"move_sequence": str}) for p in sorted(run_dir.glob("*.csv"))]
    df = pd.concat(frames, ignore_index=True)
    timeouts = df[df["result"] == "bot_timeout"]
    out = {"run": run_dir.name, "replayed_at": dt.datetime.now().isoformat(timespec="seconds"),
           "workers": 1, "move_time_limit_s": args.limit, "games": []}
    if len(timeouts):
        want = {(r.condition_id, r.strength, int(r.game_id)): r for r in timeouts.itertuples()}
        tasks = build_tasks(run_dir, meta["conditions"], meta["levels"], meta["games"], meta["k"],
                            meta["master_seed"], 1.0)
        tasks = [replace(t, move_time_limit_s=args.limit, real_guard_s=args.limit, out_file="")
                 for t in tasks if (t.condition_id, t.strength, t.game_id) in want]

        from .loader import load

        prod = load(use_rust=meta["use_rust"])
        for t in tasks:
            orig = want[(t.condition_id, t.strength, t.game_id)]
            t0 = time.perf_counter()
            row = play_game(prod, t, meta["calibration"])
            o_moves, r_moves = _moves(orig.move_sequence), _moves(row["move_sequence"])
            rec = {
                "condition_id": t.condition_id, "strength": t.strength, "game_id": t.game_id,
                "original_plies": int(orig.num_moves), "original_max_move_s": round(float(orig.x_max_move_ms) / 1000, 2),
                "replay_result": row["result"], "replay_win_type": row["win_type"],
                "replay_plies": int(row["num_moves"]),
                "replay_max_move_s": round(float(row["x_max_move_ms"]) / 1000, 2),
                "replay_max_move_virtual_s": round(float(row["x_max_move_virtual_ms"]) / 1000, 3),
                "replay_game_s": round(time.perf_counter() - t0, 1),
                "same_moves_until_original_stop": r_moves[:len(o_moves)] == o_moves,
            }
            out["games"].append(rec)
            print(json.dumps(rec), flush=True)
    (run_dir / "timeout_replay.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"wrote {run_dir / 'timeout_replay.json'} ({len(out['games'])} games)")


if __name__ == "__main__":
    main()
