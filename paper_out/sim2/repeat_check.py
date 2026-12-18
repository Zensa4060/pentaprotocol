import csv, sys, json, glob
from sim.runner import _init_worker, _play_once
from sim.game import GameTask
run = glob.glob("results/dry/*dry")[0]
_init_worker(True, json.load(open(run + "/run_meta.json"))["calibration"], False, "below_normal")
cid, st = sys.argv[1:3]
for x in list(csv.DictReader(open(f"{run}/{cid}_{st}.csv", encoding="utf-8")))[:2]:
    y = _play_once(GameTask(int(x["game_id"]), cid, st, int(x["seed"]), 4))
    print(cid, x["game_id"], "same" if y["move_sequence"] == x["move_sequence"] and y["result"] == x["result"] else "DIFFERENT")
