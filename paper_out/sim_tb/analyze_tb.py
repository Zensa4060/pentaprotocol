"""Timebreaker statistics and Fig. 7. Same methods as sim/analyze.py; its own Holm family.
Usage: analyze_tb.py <census dir> <tests dir> [out tables dir] [out figure stem]"""
import glob, json, sys
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from sim.analyze import wilson, newcombe_paired, mde_paired
CEN, TST = sys.argv[1:3]
OUT = Path(sys.argv[3] if len(sys.argv) > 3 else "../paper/tables")
FIG = Path(sys.argv[4] if len(sys.argv) > 4 else "../paper/figures/fig7_timebreaker")
ST = ["normal", "machine_god"]; LAB = {"normal": "Normal", "machine_god": "Machine God"}
def get(d, c, s):
    g = pd.read_csv(f"{d}/B6-TB-{c}_{s}.csv").drop_duplicates("game_id").set_index("game_id").sort_index()
    assert g.result.isin(["P1_win", "P2_win", "draw"]).all(), (c, s, g.result.value_counts())
    return g
CONDS = ["NONE", "T1", "C1", "L1", "T2", "C2", "L2"]
D = {(c, s): get(TST, c, s) for c in CONDS for s in ST}
rows, tests = [], []
def add(**k): tests.append(k)
def paired(label, x, y, s, side):
    A, B = D[(x, s)], D[(y, s)]; assert A.index.equals(B.index)
    u, v = A.result.eq(side), B.result.eq(side)
    a, b, c, d = int((u & v).sum()), int((u & ~v).sum()), int((~u & v).sum()), int((~u & ~v).sum())
    df, lo, hi = newcombe_paired(a, b, c, d)
    add(test=label, strength=s, n=len(A), diff=100*df, lo=100*lo, hi=100*hi, mde=100*mde_paired(len(A), (b+c)/len(A)) if b + c else 0,
        same_games=int((A.move_sequence == B.move_sequence).sum()), p=stats.binomtest(b, b + c).pvalue if b + c else 1.0)
for s in ST:
    for h, side, o in ((1, "P1_win", "P2_win"), (2, "P2_win", "P1_win")):
        for k in "NTCL":
            c = "NONE" if k == "N" else f"{k}{h}"; g = D[(c, s)]
            w, l = int(g.result.eq(side).sum()), int(g.result.eq(o).sum()); lo, hi = wilson(w, w + l); wl, wh = wilson(w, len(g))
            r = dict(condition=c, strength=s, holder_plays="first" if h == 1 else "second", n=len(g), holder=w, other=l, draw=len(g)-w-l,
                     holder_pct=100*w/len(g), plo=100*wl, phi=100*wh, other_pct=100*l/len(g), draw_pct=100*(len(g)-w-l)/len(g), share=100*w/(w+l), lo=100*lo, hi=100*hi,
                     p=stats.binomtest(w, w + l).pvalue, sprung_opp=100*g.x_trap_by.eq("opponent").mean(), sprung_holder=100*g.x_trap_by.eq("holder").mean(),
                     clock_max=g[["x_clock_p1_s", "x_clock_p2_s"]].max().max(), won_by_opp_stone=100*sum(a == side and b == "opponent" and t == n - 1 for a, b, t, n in zip(g.result, g.x_trap_by, g.x_trap_ply, g.num_moves))/len(g))
            r.update({f"win_{t}": int(g.win_type.eq(t).sum()) for t in ("pattern", "line", "chain", "none")}); rows.append(r)
            if k == "L" or (k == "N" and h == 1): add(test=f"{c}: holder share vs 50%", strength=s, n=w+l, diff=r["share"], lo=r["lo"], hi=r["hi"], p=r["p"])
            if k != "N": paired(f"{c} - NONE (holder win)", c, "NONE", s, side)
        paired(f"L{h} - T{h} (holder win)", f"L{h}", f"T{h}", s, side)
R, T = pd.DataFrame(rows), pd.DataFrame(tests); T["p_holm"] = multipletests(T.p, method="holm")[1]
C = pd.concat(get(CEN, f"ALL{h}", s) for h in (1, 2) for s in ST)
C["win"] = [r == h + "_win" for r, h in zip(C.result, C.x_holder)]; C["draw"] = C.result.eq("draw")
M = C.groupby(["strength", "x_trap"]).agg(games=("win", "size"), holder_win_pct=("win", lambda v: 100*v.mean()), draw_pct=("draw", lambda v: 100*v.mean())).reset_index()
Q = C.groupby(["strength", "x_holder"]).agg(games=("win", "size"), holder_win_pct=("win", lambda v: 100*v.mean()), draw_pct=("draw", lambda v: 100*v.mean())).reset_index()
OUT.mkdir(exist_ok=True, parents=True)
for n, d in (("tb_results", R), ("tb_tests", T), ("tb_census", M), ("tb_census_order", Q)): d.to_csv(OUT / f"{n}.csv", index=False)
pd.set_option("display.width", 260, "display.max_columns", 40, "display.max_rows", 99, "display.float_format", lambda v: f"{v:.3g}" if abs(v) < .01 else f"{v:.2f}")
print(R.drop(columns=["p", "holder", "other", "draw"]).to_string()); print(T.to_string()); print(Q.to_string())
def grp(c):
    a, b = ord(c[0]) - 65, int(c[1:]) - 1
    return tuple(sorted((min(a, 5 - a), min(b, 5 - b))))
print(M.assign(g=M.x_trap.map(grp)).groupby(["strength", "g"])[["games", "holder_win_pct", "draw_pct"]].agg({"games": "sum", "holder_win_pct": "mean", "draw_pct": "mean"}).to_string())
# figure
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 6.5, "axes.titlesize": 7, "axes.linewidth": 0.6, "legend.fontsize": 6})
chosen = json.load(open("results/chosen_cell.json")) if Path("results/chosen_cell.json").exists() else {s: [2, 2] for s in ST}
fig = plt.figure(figsize=(3.4, 3.9)); gs = fig.add_gridspec(2, 2, height_ratios=[1, .92], hspace=.28, wspace=.16, left=.125, right=.99, top=.95, bottom=.125)
lo_, hi_ = M.holder_win_pct.min(), M.holder_win_pct.max()
for j, s in enumerate(ST):
    ax = fig.add_subplot(gs[0, j]); ax.set_title(f"6×6 {LAB[s]}", pad=3)
    for r in M[M.strength == s].itertuples():
        c, k = ord(r.x_trap[0]) - 65, int(r.x_trap[1:]) - 1; v = (r.holder_win_pct - lo_) / (hi_ - lo_)
        ax.add_patch(Rectangle((c, k), 1, 1, fc=str(.96 - .62*v), ec="white", lw=.6)); ax.text(c + .5, k + .5, f"{r.holder_win_pct:.0f}", ha="center", va="center", fontsize=5.5, color="white" if v > .6 else "black")
    ax.add_patch(Rectangle((chosen[s][1] + .04, chosen[s][0] + .04), .92, .92, fill=False, ec="black", lw=1.5)); ax.set_xlim(0, 6); ax.set_ylim(0, 6); ax.set_aspect("equal")
    ax.set_xticks([i + .5 for i in range(6)], "ABCDEF", fontsize=5.5); ax.set_yticks([i + .5 for i in range(6)], range(1, 7), fontsize=5.5); ax.tick_params(length=0, pad=1.5)
    for q in ax.spines.values(): q.set_visible(False)
ax = fig.add_subplot(gs[1, :]); X = [0, 1, 2, 3, 4.5, 5.5, 6.5, 7.5]
for off, s, col in ((-.2, ST[0], "#c8c8c8"), (.2, ST[1], "#4d4d4d")):
    for x, r in zip(X, R[R.strength == s].itertuples()):
        ax.bar(x + off, r.holder_pct, .37, color=col, yerr=[[r.holder_pct - r.plo], [r.phi - r.holder_pct]], error_kw=dict(ecolor="black", elinewidth=.7, capsize=1.6, capthick=.7), zorder=2)
        ax.text(x + off, r.phi + 1.5, f"{r.holder_pct:.0f}", ha="center", va="bottom", fontsize=5.2)
ax.set_xticks(X, ["None", "Trap\nonly", "Clock\nonly", "Both\n(live)"] * 2, fontsize=5.5); ax.tick_params(axis="y", labelsize=6); ax.set_ylim(0, 105); ax.set_ylabel("Holder's win rate, %")
for x, t in ((1.5, "Holder first"), (6, "Holder second")): ax.text(x, -.235, t, transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=6.5, weight="bold")
ax.grid(axis="y", color="#ddd", lw=.4, zorder=0); ax.spines[["top", "right"]].set_visible(False)
ax.legend(handles=[Patch(color="#c8c8c8", label="Normal"), Patch(color="#4d4d4d", label="Machine God")], loc="lower center", bbox_to_anchor=(.5, .99), ncol=2, frameon=False, handlelength=1.4)
for e in ("png", "pdf"): fig.savefig(f"{FIG}.{e}", dpi=300)
