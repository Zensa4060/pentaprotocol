"""Independent check: replays every move list with its own turn, trap, win and chain rules (does not use the game engine)."""
import csv, glob, sys, collections
sys.setrecursionlimit(10000)
from sim.loader import load
from sim.tb import placements
PL = placements(load()); N = 6
AT = collections.defaultdict(list)
for q in PL:
    for c in q: AT[c].append(q)
bad, stat, rep = [], collections.Counter(), collections.defaultdict(dict)
for f in sorted(x for p in sys.argv[1:] for x in glob.glob(p + "/B6-*.csv")):
    for x in csv.DictReader(open(f, encoding="utf-8")):
        cid, tag = x["condition_id"], f"{x['condition_id']}/{x['strength']}/{x['game_id']}"
        fail = lambda m: bad.append(f"{tag}: {m}")
        stat["games"] += 1
        if x["result"] not in ("P1_win", "P2_win", "draw"): fail(x["result"] + x["x_error"]); continue
        mv = [(int(m[1:]) - 1, ord(m[0]) - 65) for m in x["move_sequence"].split()]
        trap = (int(x["x_trap"][1:]) - 1, ord(x["x_trap"][0]) - 65); hold = x["x_holder"][-1:]
        on = "NONE" not in cid and "-C" not in cid
        if len(set(mv)) != len(mv): fail("cell played twice")
        if x["x_movers"].split() != [str(1 + i % 2) for i in range(len(mv))]: fail("turn order")
        if trap in mv[:4] or x["x_src"][:4] != "RRRR" or "R" in x["x_src"][4:]: fail("opening")
        own, won = {"1": set(), "2": set()}, None
        for t, m in enumerate(mv):
            p = str(1 + t % 2); o = hold if on and m == trap else p
            if on and m == trap:
                stat["trap sprung by " + ("holder" if p == hold else "opponent")] += 1
                if (t, "holder" if p == hold else "opponent") != (int(x["x_trap_ply"]), x["x_trap_by"]): fail("trap log")
            own[o].add(m)
            if any(q <= own[o] for q in AT[m]): won = (t, o, p); break
        if won:
            if won[0] != len(mv) - 1 or x["result"] != f"P{won[1]}_win": fail(f"missed win {won}")
            if won[1] != won[2]: stat["opponent's own stone finished the holder's shape"] += 1
        elif len(mv) != 36: fail("ended without a win or full board")
        else: stat["full board: " + x["result"]] += 1
        if float(x["x_clock_p1_s"]) > 60 or float(x["x_clock_p2_s"]) > 60: fail("over 60 s")
        rep[(cid, x["strength"])][int(x["game_id"])] = (tuple(mv[:4]), x["move_sequence"])
for s in ("normal", "machine_god"):   # pairing: same openings in every arm; identical games between arms
    base = rep.get(("B6-TB-NONE", s))
    for (c, z), g in rep.items():
        if base and z == s and "ALL" not in c:
            i = base.keys() & g.keys()
            if any(base[k][0] != g[k][0] for k in i): bad.append(f"{c} {s}: openings differ")
            stat[f"{c} {s}: same game as NONE"] = f"{sum(base[k][1] == g[k][1] for k in i)}/{len(i)}"
print(dict(stat)); print("PROBLEMS:", len(bad), *bad[:15], sep="\n")
