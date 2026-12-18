"""Keep a full run going until every planned game is in the CSVs.

Usage (from research/):
  .venv/Scripts/python.exe -m sim.supervise results/raw/run_<stamp> [--workers 12]

Runs ``python -m sim.runner full --resume <run dir>`` in a child process. When the child
exits with games still missing (it crashed or was killed), it waits and starts it again;
the runner's resume skips finished games, so nothing is played twice. It stops when no
game is left, after --max-restarts restarts, or when the runner keeps exiting without
finishing a single new game (a broken setup, not a passing problem). Restarts go to
results/run_log.txt. It also blocks Windows idle sleep while it lives.

Launch it detached from any terminal or app session (see README) so that closing them does
not stop the run. A reboot or a killed supervisor still stops it: run the same command again.
"""
from __future__ import annotations

import argparse
import os
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

from . import footprint
from .analyze import read_csv_safe
from .paths import RESEARCH_DIR, RESULTS_DIR
from .runner import build_tasks, log_line


def remaining_games(run_dir: Path) -> int:
    """Planned games of the run that are not in its CSVs yet (read-only)."""
    meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    tasks = build_tasks(run_dir, meta["conditions"], meta["levels"], meta["games"], meta["k"],
                        meta["master_seed"], 1.0, subsets=meta.get("subsets", {}))
    done: dict[str, set] = {}
    for path in {t.out_file for t in tasks}:
        p = Path(path)
        df = read_csv_safe(p) if p.exists() and p.stat().st_size else None
        done[path] = set(int(i) for i in df.game_id) if df is not None and len(df) else set()
    return sum(1 for t in tasks if t.game_id not in done[t.out_file])


def runner_command(run_dir: Path, workers: int) -> list[str]:
    return [sys.executable, "-m", "sim.runner", "full", "--resume", str(run_dir), "--workers", str(workers)]


def supervise(run_dir: Path, workers: int = 12, max_restarts: int = 50, delay_s: float = 30.0,
              max_idle_exits: int = 3, launch=None, run_log: Path | None = None) -> int:
    """Returns 0 when the run is complete, 1 if it gave up."""
    run_log = run_log if run_log is not None else RESULTS_DIR / "run_log.txt"
    launch = launch or (lambda: subprocess.call(runner_command(run_dir, workers), cwd=RESEARCH_DIR))

    def note(msg):
        line = f"[{dt.datetime.now().isoformat(timespec='seconds')}] {run_dir.name}: supervisor: {msg}"
        print(line, flush=True)
        log_line(line, run_log)

    note(f"started (pid {os.getpid()}); {footprint.keep_awake()}")
    restarts = idle = 0
    left = remaining_games(run_dir)
    try:
        while left > 0:
            code = launch()
            now_left = remaining_games(run_dir)
            if now_left == 0:
                left = 0
                break
            idle = idle + 1 if now_left >= left else 0
            note(f"runner exited with code {code}, {now_left:,} games left "
                 f"({left - now_left:,} finished in that session)")
            left = now_left
            if idle >= max_idle_exits:
                note(f"stopping: {idle} runner sessions in a row finished no game; fix the cause, then "
                     "start the supervisor again")
                return 1
            if restarts >= max_restarts:
                note(f"stopping after {restarts} restarts")
                return 1
            restarts += 1
            note(f"restart {restarts}/{max_restarts} in {delay_s:g} s")
            time.sleep(delay_s)
    finally:
        footprint.allow_sleep()
    note("complete: every planned game is in the CSVs")
    return 0


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--max-restarts", type=int, default=50)
    ap.add_argument("--delay", type=float, default=30.0, help="seconds before a restart")
    args = ap.parse_args(argv)
    sys.exit(supervise(Path(args.run_dir).resolve(), args.workers, args.max_restarts, args.delay))


if __name__ == "__main__":
    main()
