"""After the full run finishes: copy the final tables/figures from the research worktree and rebuild the paper."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(r"C:/pentaprotocol/.claude/worktrees/funny-shamir-91580d/research/paper")
DST = Path(__file__).resolve().parent / "paper"
meta = json.loads((SRC / "tables" / "tables_meta.json").read_text(encoding="utf-8"))
if not meta["source"].get("complete"):
    sys.exit(f"Run not complete yet: {meta.get('interim')}")
for sub in ("tables", "figures"):
    for f in (SRC / sub).iterdir():
        shutil.copy2(f, DST / sub / f.name)
print("copied final tables and figures:", meta["source"]["games_done"], "games")
subprocess.run([sys.executable, str(Path(__file__).with_name("build_paper.py"))], check=True)
