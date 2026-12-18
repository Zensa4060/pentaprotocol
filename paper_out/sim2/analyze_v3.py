"""Design v3 statistics. Same methods as sim/analyze.py; its own Holm family (follow-up study)."""
import csv, glob, json, collections
from pathlib import Path
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from sim.analyze import wilson, newcombe_paired, mde_paired
BASE = "C:/pentaprotocol/.claude/worktrees/funny-shamir-91580d/research/results/raw/run_20261218T164713/"
OUT = Path("C:/pentaprotocol/paper_out/paper/tables")
def get(f):
    d = pd.read_csv(f, usecols=["game_id","condition_id","strength","result","win_type","winning_pattern_id","banned_patterns","num_moves","move_sequence","active_patterns","x_movers"] + (["x_token_why","x_token_ply","x_holder"] if "combined" in f else []))
    return d.drop_duplicates("game_id").set_index("game_id")
D = {(Path(f).stem.split("_")[0], Path(f).stem.split("_")[1]): get(f.replace("\\", "/")) for f in glob.glob("results/combined_v3/*.csv")}
for s in ("hard", "danger"):
    for c in ("B7-FREE", "B7-BAN2"): D[(c, s)] = get(f"{BASE}{c}_{s}.csv")
ST = {"5": ["medium", "hard"], "7": ["hard", "danger"]}
rows, tests = [], []
def rate(c, s):
    g = D[(c, s)]; r = g.result.value_counts(); a, b, d = (int(r.get(k, 0)) for k in ("P1_win", "P2_win", "draw")); lo, hi = wilson(a, a + b)
    return dict(condition=c, strength=s, n=len(g), p1=a, p2=b, draw=d, p1_pct=100*a/len(g), p2_pct=100*b/len(g), draw_pct=100*d/len(g), share=100*a/(a+b), lo=100*lo, hi=100*hi, p=stats.binomtest(a, a + b).pvalue)
def paired(label, x, y, s, side="P1_win", side2=None):
    A, B = D[(x, s)], D[(y, s)]; i = A.index.intersection(B.index)
    u, v = A.loc[i].result.eq(side), B.loc[i].result.eq(side2 or side)
    a, b, c, d = int((u & v).sum()), int((u & ~v).sum()), int((~u & v).sum()), int((~u & ~v).sum())
    df, lo, hi = newcombe_paired(a, b, c, d)
    tests.append(dict(test=label, strength=s, n=len(i), diff=100*df, lo=100*lo, hi=100*hi, mde=100*mde_paired(len(i), (b+c)/len(i)), p=stats.binomtest(b, b + c).pvalue if b + c else 1.0))
for n in "57":
    for s in ST[n]:
        for a in ("FREE", "PEN"):
            r = rate(f"B{n}-{a}-CB", s); rows.append(r); tests.append(dict(test=f"{r['condition']}: P1 share vs 50%", strength=s, n=r["p1"]+r["p2"], diff=r["share"], lo=r["lo"], hi=r["hi"], p=r["p"]))
        paired(f"B{n}-PEN-CB - B{n}-FREE-CB (P1 win)", f"B{n}-PEN-CB", f"B{n}-FREE-CB", s)
MB = [f"B7-MB-{x}" for x in ("H1E", "H1S", "H2E", "H2S")]
for s in ST["7"]:
    for c in MB:
        r = rate(c, s); H = "p1" if "H1" in c else "p2"; h = r[H]; dec = r["p1"] + r["p2"]; lo, hi = wilson(h, dec)
        r.update(holder_pct=100*h/r["n"], banner_pct=100*(dec-h)/r["n"], holder_share=100*h/dec, hlo=100*lo, hhi=100*hi); rows.append(r)
        tests.append(dict(test=f"{c}: holder share vs 50%", strength=s, n=dec, diff=100*h/dec, lo=100*lo, hi=100*hi, p=r["p"]))
        paired(f"{c} - B7-FREE (P1 win)", c, "B7-FREE", s)
    for h, side in (("H1", "P1_win"), ("H2", "P2_win")): paired(f"{h}: early - saved token (holder win)", f"B7-MB-{h}E", f"B7-MB-{h}S", s, side)
    for t in "ES": paired(f"holder first - second, {t} (holder win)", f"B7-MB-H1{t}", f"B7-MB-H2{t}", s, "P1_win", "P2_win")
T = pd.DataFrame(tests); T["p_holm"] = multipletests(T.p, method="holm")[1]
R = pd.DataFrame(rows)
cen = []
for n in "57":
    for s in ST[n]:
        for a in ("FREE", "PEN"):
            r = rate(f"B{n}-{a}-ALL", s); r["cells"] = r["n"]; cen.append(r)
C = pd.DataFrame(cen)
OUT.mkdir(exist_ok=True); R.to_csv(OUT/"v3_results.csv", index=False); T.to_csv(OUT/"v3_tests.csv", index=False); C.to_csv(OUT/"v3_census.csv", index=False)
pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 99, "display.float_format", lambda v: f"{v:.3g}" if abs(v) < .01 else f"{v:.2f}")
print(R.drop(columns=["p"]).to_string()); print(T.to_string()); print(C.drop(columns=["p","cells"]).to_string())
print("\nbot's own first two reply stones, and the census result of that pair")
for n in "57":
    for s in ST[n]:
        g = D[(f"B{n}-PEN-CB", s)]; q = D[(f"B{n}-PEN-ALL", s)]
        look = {(x.active_patterns, frozenset(x.move_sequence.split()[1:3])): x.result for x in q.itertuples()}
        cnt = collections.Counter((x.active_patterns, frozenset(x.move_sequence.split()[1:3])) for x in g.itertuples())
        for k, v in cnt.items(): print(n, s, k[0], sorted(k[1]), v, look.get(k))
        qq = q.assign(pair=[tuple(m.split()[1:3]) for m in q.move_sequence]); w = qq[qq.result == "P2_win"].groupby("pair").size().sort_values(ascending=False)
        near = qq.pair.map(lambda t: sum(max(abs(ord(c[0])-65-int(n)//2), abs(int(c[1:])-1-int(n)//2)) == 1 for c in t))
        print("   P1/P2/draw % by reply stones touching the centre:", {int(k): [round(100*(v.result == z).mean(), 1) for z in ("P1_win","P2_win","draw")] + [len(v)] for k, v in qq.groupby(near)}, "best pairs", list(w.head(3).items()))
print("\nMindbreaker: token use, win types, wins with a banned shape")
for s in ST["7"]:
    for c in MB:
        g = D[(c, s)]; ban = sum((x.result != "draw") and x.winning_pattern_id in str(x.banned_patterns).split("|") for x in g.itertuples())
        h = "P1_win" if "H1" in c else "P2_win"
        print(c, s, g.x_token_why.value_counts().to_dict(), {k: v for k, v in g.win_type.value_counts().items()}, "banner wins by banned shape", ban, "holder win % when token=win:", round(100*g[g.x_token_why == "win"].result.eq(h).mean(), 1))
g = []
for n in "57":
    for s in ST[n]:
        q = D[(f"B{n}-PEN-ALL", s)]; m = int(n) // 2
        k = q.move_sequence.map(lambda t: sum(max(abs(ord(c[0])-65-m), abs(int(c[1:])-1-m)) == 1 for c in t.split()[1:3]))
        for j, v in q.groupby(k): g.append([f"{n}×{n}", s.title(), j, len(v)] + [round(100*(v.result == z).mean(), 1) for z in ("P1_win", "P2_win", "draw")])
pd.DataFrame(g, columns=["Board","Strength","Stones next to centre","Games","P1 %","P2 %","Draw %"]).to_csv(OUT/"v3_census_by_distance.csv", index=False)
