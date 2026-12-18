"""Change the design of an existing run without touching its finished games.

Usage:  python -m sim.plans amend <run_dir> --design v2 [--reason "..."]
        python -m sim.runner full --resume <run_dir>          # then continue it

``amend`` keeps every finished game (the CSVs are not modified). It copies the original
``run_meta.json`` byte for byte to ``run_meta.v1.json`` (once), then rewrites
``run_meta.json`` with the new condition list and seed subsets, and appends an entry to
``design_history`` (what changed, when, why, and how many games each condition had
finished). ``--resume`` then plays only the games the new plan still needs.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path

from .conditions import FULL_CONDITION_IDS, FULL_SUBSETS
from .analyze import read_csv_safe
from .paths import RESULTS_DIR
from .runner import git_commit, log_line

DESIGNS = {
    "v2": {
        "conditions": FULL_CONDITION_IDS,
        "subsets": FULL_SUBSETS,
        "reason": ("With random openings the first move is the centre in only ~4% (5x5) / ~2% (7x7) of games, so "
                   "under paired seeds ~96-98% of PEN games are exact copies of FREE games. The penalty is now "
                   "tested on forced-centre conditions (FREE-C vs PEN-C: move 1 is always the centre, K random moves "
                   "from move 2). B5/B7-PEN run only on the centre-first seeds (the secondary test); all other "
                   "finished games are kept."),
    },
}


def finished_counts(run_dir: Path) -> dict[str, int]:
    counts = {}
    for p in sorted(run_dir.glob("*.csv")):  # read-only
        df = read_csv_safe(p)
        counts[p.stem] = int((df["result"] != "").sum()) if len(df) else 0
    return counts


def amend(run_dir: Path, design: str, reason: str | None = None) -> dict:
    meta_path = run_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("design_version") == design:  # already amended: change nothing
        return dict(meta["design_history"][-1], already=True)
    d = DESIGNS[design]
    v1 = run_dir / "run_meta.v1.json"
    if not v1.exists():
        shutil.copyfile(meta_path, v1)
    entry = {
        "at": dt.datetime.now().isoformat(timespec="seconds"),
        "design": design,
        "from_conditions": meta["conditions"], "from_subsets": meta.get("subsets", {}),
        "to_conditions": list(d["conditions"]), "to_subsets": dict(d["subsets"]),
        "reason": reason or d["reason"],
        "finished_games_at_amend": finished_counts(run_dir),
        "git_commit": git_commit(),
    }
    meta["conditions"] = list(d["conditions"])
    meta["subsets"] = dict(d["subsets"])
    meta["design_version"] = design
    meta.setdefault("design_history", []).append(entry)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return entry


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("amend")
    a.add_argument("run_dir")
    a.add_argument("--design", choices=sorted(DESIGNS), required=True)
    a.add_argument("--reason", default=None)
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir).resolve()
    entry = amend(run_dir, args.design, args.reason)
    if entry.get("already"):
        print(f"{run_dir.name} is already on design {args.design} (amended {entry['at']}); nothing changed")
        return
    log_line(f"[{entry['at']}] {run_dir.name}: plan amended to design {args.design} at git "
             f"{entry['git_commit'][:10]}; finished games kept: {sum(entry['finished_games_at_amend'].values())}; "
             f"conditions={entry['to_conditions']} subsets={entry['to_subsets']}", RESULTS_DIR / "run_log.txt")
    print(json.dumps({k: entry[k] for k in ("at", "design", "to_conditions", "to_subsets")}, indent=2))


if __name__ == "__main__":
    main()
