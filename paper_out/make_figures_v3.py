"""Figures 2-6 of the paper, from the follow-up run (P2's moves chosen by the bot, live Mindbreaker rules).

Inputs: paper/tables/main_summary_table.csv (main run), paper/tables/v3_results.csv, sim2/results/combined_v3/*.csv.
Figures are drawn at column width (3.4 in), so fonts keep their size in the paper.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Patch, Rectangle

ROOT = Path(__file__).resolve().parent
TAB, FIG, RAW = ROOT / "paper" / "tables", ROOT / "paper" / "figures", ROOT / "sim2" / "results" / "combined_v3"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 6.5, "axes.titlesize": 7, "axes.labelsize": 6.5,
                     "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.linewidth": 0.6, "hatch.linewidth": 0.5})
LIGHT, DARK, EB = "#c8c8c8", "#4d4d4d", dict(ecolor="black", elinewidth=0.7, capsize=1.6, capthick=0.7)
main = pd.read_csv(TAB / "main_summary_table.csv")
v3 = pd.read_csv(TAB / "v3_results.csv")
LO = {5: "medium", 6: "normal", 7: "hard"}
HI = {5: "hard", 6: "machine_god", 7: "danger"}


def rates(cid, strength):
    """(P1 win rate, lo, hi), (P1 share of decisive, lo, hi) in percent."""
    if "-CB" in cid:
        r = v3[(v3.condition == cid) & (v3.strength == strength)].iloc[0]
        n, p = r.n, r.p1 / r.n
        z = 1.959963984540054
        c, h = (p + z * z / (2 * n)) / (1 + z * z / n), z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
        return (100 * p, 100 * (c - h), 100 * (c + h)), (r.share, r.lo, r.hi)
    r = main[(main.condition_id == cid) & (main.strength == strength)].iloc[0]
    return ((100 * r.p1_rate, 100 * r.p1_ci_lo, 100 * r.p1_ci_hi),
            (100 * r.p1_share_decisive, 100 * r.p1_share_ci_lo, 100 * r.p1_share_ci_hi))


GROUPS = [(0, 5, "B5-PEN*", "Live\nrules"), (1, 5, "B5-FREE-CB", "Centre,\n1 move"), (2, 5, "B5-PEN-CB", "Centre,\n2 moves"),
          (3, 5, "B5-BLOCK", "Centre\nblocked"), (4.27, 6, "B6-BASE", "Live\nrules"), (5.55, 7, "B7-PEN*", "Live\nrules"),
          (6.55, 7, "B7-FREE-CB", "Centre,\n1 move"), (7.55, 7, "B7-PEN-CB", "Centre,\n2 moves"), (8.55, 7, "B7-BLOCK", "Centre\nblocked")]


def grouped(which, ylabel, name, ref=None):
    fig, ax = plt.subplots(figsize=(3.4, 2.35))
    w = 0.38
    for x, b, cid, _ in GROUPS:
        for off, s, col in ((-w / 2 - 0.02, LO[b], LIGHT), (w / 2 + 0.02, HI[b], DARK)):
            m, lo, hi = rates(cid, s)[which]
            ax.bar(x + off, m, w, color=col, yerr=[[m - lo], [hi - m]], error_kw=EB, zorder=2)
            ax.text(x + off, hi + 1.5, f"{m:.0f}", ha="center", va="bottom", fontsize=5.2)
    if ref:
        ax.axhline(ref, color="black", lw=0.8, ls="--", zorder=3)
    ax.set_xticks([g[0] for g in GROUPS], [g[3] for g in GROUPS], fontsize=4.8)
    ax.set_xlim(-0.5, 9.05)
    for x, t in ((1.5, "5×5"), (4.27, "6×6"), (7.05, "7×7")):
        ax.text(x, -0.225, t, transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=7, weight="bold")
    ax.set_ylim(0, 105)
    ax.set_ylabel(ylabel)
    ax.grid(axis="y", color="#dddddd", lw=0.4, zorder=0)
    ax.tick_params(length=2, width=0.5)
    fig.legend(handles=[Patch(color=LIGHT, label="Lower strength (Medium / Normal / Hard)"),
                        Patch(color=DARK, label="Higher (Hard / Machine God / Danger)")],
               loc="upper center", ncol=2, frameon=False, fontsize=5.3, columnspacing=1, handlelength=1.2)
    fig.subplots_adjust(left=0.122, right=0.998, top=0.91, bottom=0.215)
    save(fig, name)


def save(fig, name):
    fig.savefig(FIG / f"{name}.png", dpi=400)
    fig.savefig(FIG / f"{name}.pdf")
    plt.close(fig)


def reply_maps():
    """P2 win rate over every pair of replies that contains a cell (census), with the pairs P2's bot chose."""
    fig, axes = plt.subplots(2, 2, figsize=(3.4, 3.55))
    out = []
    for ax, (b, s) in zip(axes.flat, ((5, "medium"), (5, "hard"), (7, "hard"), (7, "danger"))):
        d = pd.read_csv(RAW / f"B{b}-PEN-ALL_{s}.csv")
        m = d.move_sequence.str.split()
        won = d.result == "P2_win"
        pairs = pd.read_csv(RAW / f"B{b}-PEN-CB_{s}.csv").move_sequence.str.split().str[1:3].map(lambda t: tuple(sorted(t)))
        chosen = {c for p in set(pairs) for c in p}
        cid = {5: "C3", 7: "D4"}[b]
        for i in range(b):
            for j in range(b):
                cell = "ABCDEFG"[i] + str(j + 1)
                if cell == cid:
                    ax.add_patch(Rectangle((i, j), 1, 1, fc="black", ec="white", lw=0.8))
                    ax.text(i + .5, j + .5, "P1", color="white", ha="center", va="center", fontsize=5, weight="bold")
                    continue
                has = (m.str[1] == cell) | (m.str[2] == cell)
                v = 100 * won[has].mean()
                out.append([f"{b}x{b}", s, cell, int(has.sum()), round(v, 1), cell in chosen])
                g = 0.97 - 0.62 * min(v, 60) / 60
                ax.add_patch(Rectangle((i, j), 1, 1, fc=str(g), ec="white", lw=0.8))
                ax.text(i + .5, j + .5, f"{v:.0f}", ha="center", va="center", fontsize=5 if b == 7 else 5.8,
                        color="white" if g < 0.55 else "black")
                if cell in chosen:
                    ax.add_patch(Rectangle((i + .07, j + .07), .86, .86, fill=False, ec="black", lw=1.3))
        ax.set_xlim(0, b), ax.set_ylim(0, b)
        ax.set_aspect("equal")
        ax.set_xticks([k + .5 for k in range(b)], list("ABCDEFG"[:b]))
        ax.set_yticks([k + .5 for k in range(b)], range(1, b + 1))
        ax.tick_params(length=0, pad=1)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_title(f"{b}×{b} {s.title()}", pad=3)
    fig.subplots_adjust(left=0.05, right=0.99, top=0.95, bottom=0.045, wspace=0.12, hspace=0.2)
    save(fig, "fig3_reply_map")
    pd.DataFrame(out, columns=["board", "strength", "cell", "games", "p2_win_pct", "chosen_by_bot"]).to_csv(
        TAB / "v3_reply_map.csv", index=False)


def mindbreaker():
    fig, ax = plt.subplots(figsize=(3.4, 1.95))
    w = 0.38
    for x, k in enumerate(("H1E", "H1S", "H2E", "H2S")):
        for off, s, col in ((-w / 2 - 0.02, "hard", LIGHT), (w / 2 + 0.02, "danger", DARK)):
            r = v3[(v3.condition == f"B7-MB-{k}") & (v3.strength == s)].iloc[0]
            ax.bar(x + off, r.holder_share, w, color=col, error_kw=EB, zorder=2,
                   yerr=[[r.holder_share - r.hlo], [r.hhi - r.holder_share]])
            ax.text(x + off, r.hhi + 1.5, f"{r.holder_share:.0f}", ha="center", va="bottom", fontsize=5.6)
    ax.axhline(50, color="black", lw=0.8, ls="--", zorder=3)
    ax.set_xticks(range(4), ["Holder first,\ntoken at once", "Holder first,\ntoken saved", "Holder second,\ntoken at once",
                             "Holder second,\ntoken saved"], fontsize=5.6)
    ax.set_ylim(0, 105)
    ax.set_ylabel("Token holder's share of\ndecisive games, %")
    ax.grid(axis="y", color="#dddddd", lw=0.4, zorder=0)
    ax.tick_params(length=2, width=0.5)
    fig.legend(handles=[Patch(color=LIGHT, label="7×7 Hard"), Patch(color=DARK, label="7×7 Danger")], loc="upper center",
               ncol=2, frameon=False)
    fig.subplots_adjust(left=0.165, right=0.995, top=0.9, bottom=0.155)
    save(fig, "fig4_mindbreaker")


def win_types():
    cols = [(0, 5, "B5-FREE-CB", "Centre,\n1 move"), (1, 5, "B5-PEN-CB", "Centre,\n2 moves"), (2, 5, "B5-BLOCK", "Centre\nblocked"),
            (3.4, 6, "B6-BASE", "Live\nrules"), (4.8, 7, "B7-FREE-CB", "Centre,\n1 move"), (5.8, 7, "B7-PEN-CB", "Centre,\n2 moves"),
            (6.8, 7, "B7-BLOCK", "Centre\nblocked"), (7.8, 7, "B7-MB-H1E", "Mind-\nbreaker")]
    kinds = [("pattern", "Shape", DARK, ""), ("line", "Line", "#8f8f8f", "/////"), ("chain", "Chain (full board)", "#d6d6d6", ""),
             ("draw", "Draw", "white", ".....")]
    fig, axes = plt.subplots(2, 1, figsize=(3.4, 3.3), sharex=True)
    out = []
    for ax, lv, title in ((axes[0], LO, "Lower strength (Medium / Normal / Hard)"), (axes[1], HI, "Higher strength (Hard / Machine God / Danger)")):
        for x, b, cid, _ in cols:
            if "-CB" in cid or "-MB" in cid:
                t = pd.read_csv(RAW / f"{cid}_{lv[b]}.csv")
                k = t.win_type.where(t.result != "draw", "draw").value_counts()
                n = len(t)
            else:
                r = main[(main.condition_id == cid) & (main.strength == lv[b])].iloc[0]
                n, k = r.games_valid, {"pattern": r.wins_pattern, "line": r.wins_line, "chain": r.wins_chain, "draw": r.draws}
            vals = [100 * k.get(q[0], 0) / n for q in kinds]
            assert abs(sum(vals) - 100) < 1e-6, (cid, vals)
            out.append([cid, lv[b], int(n)] + [round(v, 1) for v in vals])
            bot = 0
            for v, (_, _, c, h) in zip(vals, kinds):
                ax.bar(x, v, 0.72, bottom=bot, color=c, hatch=h, edgecolor="black", lw=0.4, zorder=2)
                bot += v
        ax.set_ylim(0, 100)
        ax.set_title(title, pad=3, fontsize=6.5)
        ax.set_ylabel("Share of games, %")
        ax.tick_params(length=2, width=0.5)
    axes[1].set_xticks([c[0] for c in cols], [c[3] for c in cols], fontsize=5.3)
    for x, t in ((1, "5×5"), (3.4, "6×6"), (6.3, "7×7")):
        axes[1].text(x, -0.27, t, transform=axes[1].get_xaxis_transform(), ha="center", va="top", fontsize=7, weight="bold")
    fig.legend(handles=[Patch(facecolor=c, hatch=h, edgecolor="black", lw=0.4, label=l) for _, l, c, h in kinds],
               loc="upper center", ncol=4, frameon=False, columnspacing=1.2)
    fig.subplots_adjust(left=0.115, right=0.995, top=0.885, bottom=0.15, hspace=0.16)
    save(fig, "fig5_win_types")
    pd.DataFrame(out, columns=["condition", "strength", "games"] + [q[0] + "_pct" for q in kinds]).to_csv(TAB / "v3_win_types.csv", index=False)


grouped(1, "P1 share of decisive games, %", "fig2_p1_share", ref=50)
reply_maps()
mindbreaker()
win_types()
grouped(0, "P1 win rate, % (draws = non-wins)", "fig6_strength")
print("figures written")
