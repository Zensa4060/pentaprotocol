"""Replay only run_v3's error rows into results/raw/run_v3_replays, then write results/combined_v3
(run_v3 with those rows replaced). run_v3 itself is only read."""
import collections, csv, glob, hashlib, json, multiprocessing as mp, os, sys
from sim.game import ALL_FIELDS, GameTask
from sim.runner import _init_worker, _run_task
RAW, REP, OUT = "results/raw/run_v3", "results/raw/run_v3_replays", "results/combined_v3"
digest = lambda: {f: hashlib.sha256(open(f, "rb").read()).hexdigest() for f in sorted(glob.glob(RAW + "/*"))}
def main():
    rows = {os.path.basename(f): list(csv.DictReader(open(f, encoding="utf-8", newline=""))) for f in sorted(glob.glob(RAW + "/*.csv"))}
    errs = [(f, x) for f, r in rows.items() for x in r if x["result"] not in ("P1_win", "P2_win", "draw")]
    print("rows", sum(map(len, rows.values())), "errors", len(errs), collections.Counter(x["x_error"].split(":")[0] for _, x in errs))
    for f, x in errs: print(" ", x["condition_id"], x["strength"], x["game_id"], x["x_error"])
    if "go" not in sys.argv: return
    before = digest(); os.makedirs(REP, exist_ok=False)
    tasks = [GameTask(int(x["game_id"]), x["condition_id"], x["strength"], int(x["seed"]), 4, out_file=f) for f, x in errs]
    calib = json.load(open(RAW + "/run_meta.json", encoding="utf-8"))["calibration"]
    with mp.get_context("spawn").Pool(6, _init_worker, (True, calib, False, "below_normal", True)) as pool:
        new = pool.map(_run_task, tasks, chunksize=1)
    with open(REP + "/replays.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ALL_FIELDS, extrasaction="ignore"); w.writeheader(); w.writerows(new)
    print("replayed", collections.Counter(x["result"] for x in new), "slowest move s", max(float(x["x_max_move_ms"] or 0) for x in new) / 1000,
          "retried", sum("_retried" in x for x in new))
    fix = {(x["_out_file"], str(x["game_id"])): x for x in new}
    os.makedirs(OUT, exist_ok=False)
    for f, r in rows.items():
        with open(f"{OUT}/{f}", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, ALL_FIELDS, extrasaction="ignore"); w.writeheader()
            w.writerows(fix.get((f, x["game_id"]), x) for x in r)
    print("raw run unchanged:", before == digest())
if __name__ == "__main__": main()
