"""Quick look: does knowing the trap help the holder's bot (T vs U)? Uses seeds from 2,000,000 on."""
import json, sys, multiprocessing as mp
from collections import Counter
from pathlib import Path
from sim import runner, footprint
from sim.game import GameTask
from sim.conditions import game_seed
if __name__ == "__main__":
    s, n = sys.argv[1], int(sys.argv[2])
    cal = json.load(open("sim/calibration.json", encoding="utf-8"))
    conds = sys.argv[3].split(",")
    tasks = [GameTask(i, c, s, game_seed(6, 2_000_000 + i), 4) for i in range(n) for c in conds]
    with mp.get_context("spawn").Pool(12, runner._init_worker, (True, cal, False, "below_normal", True)) as pool:
        rows = pool.map(runner._run_task, tasks, chunksize=1)
    for c in conds:
        r = [x for x in rows if x["condition_id"] == c]; k = Counter(x["result"] for x in r); h = r[0].get("x_holder") or "P1"
        print(c, s, len(r), dict(k), "holder win %.1f" % (100 * k[h + "_win"] / len(r)), "trap", dict(Counter(x["x_trap_by"] for x in r)),
              "clock max %.1f" % max(max(x["x_clock_p1_s"], x["x_clock_p2_s"]) for x in r), "sec/game %.1f" % (sum(x["duration_ms"] for x in r) / len(r) / 1000), [x["x_error"] for x in r if x["x_error"]][:2])
