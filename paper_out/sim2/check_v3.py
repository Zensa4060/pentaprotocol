"""Independent check of design-v3 games: replays every move list with its own turn and win rules."""
import csv, glob, sys, collections
from sim.loader import load
from sim.v3 import placements, replies
prod = load()
PL7 = placements(prod)
LINES = ("LINE", "DIAGONAL")
def pl5():
    out, n = {}, 5
    for name, base in prod.patterns5.BASE_PATTERNS_5.items():
        s = set()
        for v in prod.patterns5.generate_variants(base):
            r0, c0 = min(r for r, _ in v), min(c for _, c in v)
            for dr in range(n):
                for dc in range(n):
                    cells = frozenset((r-r0+dr, c-c0+dc) for r, c in v)
                    if all(r < n and c < n for r, c in cells): s.add(cells)
        out[name] = s
    out["LINE"] = [frozenset((i, j) for j in range(n)) for i in range(n)] + [frozenset((j, i) for j in range(n)) for i in range(n)]
    out["DIAGONAL"] = [frozenset((i, i) for i in range(n)), frozenset((i, n-1-i) for i in range(n))]
    return out
PL = {5: pl5(), 7: PL7}
bad, stat, census = [], collections.Counter(), collections.defaultdict(set)
for f in sorted(glob.glob(sys.argv[1] + "/B*.csv")):
    for x in csv.DictReader(open(f, encoding="utf-8")):
        cid, n = x["condition_id"], int(x["board"][0]); tag = f"{cid}/{x['strength']}/{x['game_id']}"
        stat["games"] += 1
        def fail(m): bad.append(f"{tag}: {m}")
        if x["result"] not in ("P1_win", "P2_win", "draw"): fail(x["result"] + x["x_error"]); continue
        mv = [(int(m[1:]) - 1, ord(m[0]) - 65) for m in x["move_sequence"].split()]
        who, src, c = x["x_movers"].split(), x["x_src"], (n//2, n//2)
        act, ban, hold = x["active_patterns"].split("|"), [b for b in x["banned_patterns"].split("|") if b], x["x_holder"][-1:]
        if len(set(mv)) != len(mv): fail("cell played twice")
        # expected turn order
        exp, p, i, tok = [], "1", 0, int(x["x_token_ply"])
        pen = "PEN" in cid
        while len(exp) < len(mv):
            two = (pen and len(exp) == 1) or (hold and len(exp) == tok)
            if hold and len(exp) == tok and p != hold: fail("token used by the wrong player")
            exp += [p] * (2 if two else 1); p = "2" if p == "1" else "1"
        if exp[:len(who)] != who: fail("turn order")
        if hold and tok >= 0: stat["token " + x["x_token_why"]] += 1
        elif hold: stat["token unused"] += 1
        if not hold and mv[0] != c: fail("centre not first")
        if hold and mv[0] == c: stat["MB centre first, no penalty"] += 1
        # openings
        want = {"FREE-CB": "FBRRRR", "PEN-CB": "FBBRRRR", "FREE-ALL": "FC", "PEN-ALL": "FCC", "MB-H1E": "BBRRRR",
                "MB-H2E": "RBBRRR", "MB-H1S": "RRRR", "MB-H2S": "RRRR"}[cid[3:]]
        if not src.startswith(want) or set(src[len(want):]) - {"B"}: fail(f"opening {src[:9]}")
        if "ALL" in cid:
            census[f].add((tuple(act), frozenset(mv[1:len(want)])))
        # wins: nobody completes a counting shape before the last move; the last one matches the result
        own = {"1": set(), "2": set()}; won = None; phantom = early = 0
        for t, (m, w) in enumerate(zip(mv, who)):
            own[w].add(m)
            if t == 0 and not hold: continue
            for name in act:
                if any(m in q and q <= own[w] for q in PL[n][name]):
                    if w == hold and name in ban: phantom += 1; early += t < len(mv) - 1
                    else: won = (t, w, name)
            if won: break
        if phantom: stat["banned shape completed by holder, no win"] += 1
        if won:
            if won[0] != len(mv) - 1 or x["result"] != f"P{won[1]}_win": fail(f"missed win {won}")
            if hold and won[1] != hold and won[2] in ban: stat["banner won with a shape banned for the holder"] += 1
        elif len(mv) != n*n or x["win_type"] not in ("chain", "none"): fail("ended without a win or full board")
        if hold and early and not x["x_ban_learned"]: fail("holder did not learn")
print(dict(stat)); print("census replies per file:", {k.split("run_")[-1][-24:]: len(v) for k, v in census.items()})
print("PROBLEMS:", len(bad), *bad[:15], sep="\n")
