"""Census -> choose the cell -> tests -> check. Safe to start again after a shutdown: continues from the saved games."""
import glob, json, subprocess, sys, time
from pathlib import Path
import sim.runner as R
def left(d):
    m = json.loads((d / "run_meta.json").read_text(encoding="utf-8"))
    t = R.build_tasks(d, m["conditions"], m["levels"], m["games"], m["k"], m["master_seed"], 1.0)
    done = {p: R.repair_and_read(Path(p)) for p in {x.out_file for x in t}}
    return sum(x.game_id not in done[x.out_file] for x in t)
def stage(tag, conds, games):
    for _ in range(20):
        d = glob.glob(f"results/raw/run_*_{tag}")
        if d and not left(Path(d[0])): return d[0]
        subprocess.call([sys.executable, "-m", "sim.runner", "full"] + (["--resume", d[0]] if d else ["--conditions", conds, "--games", str(games), "--k", "4", "--tag", tag]) + ["--workers", "12"])
        time.sleep(5)
    sys.exit("gave up: " + tag)
if __name__ == "__main__":
    c = stage("census", "B6-TB-ALL1,B6-TB-ALL2", 900)
    if not Path("results/chosen_cell.json").exists(): subprocess.check_call([sys.executable, "choose_cell.py", c])
    t = stage("tests", ",".join("B6-TB-" + x for x in ("NONE", "T1", "T2", "C1", "C2", "L1", "L2")), 1000)
    print("ALL DONE", c, t, flush=True)
