"""Build the IEEE-style two-column draft from the analysis outputs in this folder."""
import csv
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parent
TAB = ROOT / "paper" / "tables"
FIG = ROOT / "paper" / "figures"
OUT = ROOT / "paper" / "PentaProtocol_Paper_IEEE.docx"


def board_figure():
    fig, axes = plt.subplots(1, 3, figsize=(7, 2.5))
    for ax, n in zip(axes, (5, 6, 7)):
        for i in range(n + 1):
            ax.plot([0, n], [i, i], color="black", lw=0.8)
            ax.plot([i, i], [0, n], color="black", lw=0.8)
        if n % 2:
            c = n // 2
            ax.add_patch(plt.Rectangle((c, c), 1, 1, color="0.55"))
            name = {5: "C3", 7: "D4"}[n]
            ax.text(c + 0.5, c + 0.5, name, ha="center", va="center", fontsize=8, color="white", weight="bold")
            ax.set_title(f"{n}×{n} (centre {name})", fontsize=9)
        else:
            ax.set_title(f"{n}×{n} (no single centre)", fontsize=9)
        ax.set_aspect("equal")
        ax.axis("off")
    fig.tight_layout()
    p = FIG / "fig0_boards.png"
    fig.savefig(p, dpi=300)
    fig.savefig(FIG / "fig0_boards.pdf")
    return p


def read(name):
    with open(TAB / f"{name}.csv", encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))


def raw(name):
    with open(TAB / f"{name}.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def set_cols(section, n):
    cols = section._sectPr.xpath("./w:cols")
    el = cols[0] if cols else OxmlElement("w:cols")
    el.set(qn("w:num"), str(n))
    el.set(qn("w:space"), "360")
    if not cols:
        section._sectPr.append(el)


doc = Document()
st = doc.styles["Normal"]
st.font.name = "Times New Roman"
st.font.size = Pt(10)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Inches(0.7))
sec.top_margin = sec.bottom_margin = Inches(0.75)


def P(text="", bold=False, italic=False, size=None, align=None, after=4):
    p = doc.add_paragraph()
    # **x** -> bold runs
    parts = text.split("**")
    for i, part in enumerate(parts):
        r = p.add_run(part)
        r.bold = bold or (i % 2 == 1)
        r.italic = italic
        if size:
            r.font.size = Pt(size)
    if align:
        p.alignment = align
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(after)
    return p


def H(text, level=1):
    p = doc.add_paragraph()
    r = p.add_run(text.upper() if level == 1 else text)
    r.font.size = Pt(10)
    r.bold = level == 1
    r.italic = level == 2
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if level == 1 else WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True


def table(rows, caption, cols=None, size=6.5):
    P(caption, size=8, align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    if cols:
        rows = [[r[i] for i in cols] for r in rows]
    # true minus signs, so that "[-1.2" is not broken after the hyphen; column widths follow the content
    rows = [[re.sub(r"(?<![\w\d])-(?=\d)", "−", v.strip()) for v in r] for r in rows]
    ncol = len(rows[0])
    wide = lambda w, k: len(w) * size * (0.8 if k == 0 and w.isalpha() and w.isupper() else 0.56)  # capitals in bold headers
    low = [max(wide(w, k) for k, r in enumerate(rows) for w in r[j].split() or [""]) + 5.5 for j in range(ncol)]  # longest word, pt
    full = [max(max(len(r[j]) for r in rows[1:]) * size * 0.5 + 5.5, low[j]) for j in range(ncol)]
    room = 3.42 * 72 - sum(low)
    grow = [f - l for f, l in zip(full, low)]
    need = [l + room * (g / sum(grow) if sum(grow) else 1 / ncol) for l, g in zip(low, grow)]
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.autofit = False
    for j, w in enumerate(need):
        t.columns[j].width = Pt(w)
    mar = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), "45")
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    t._tbl.tblPr.append(mar)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            cell = t.cell(i, j)
            cell.width = t.columns[j].width
            if j == 0:
                trPr = t.rows[i]._tr.get_or_add_trPr()
                trPr.append(OxmlElement("w:cantSplit"))
                if i == 0:
                    trPr.append(OxmlElement("w:tblHeader"))
            cell.text = ""
            run = cell.paragraphs[0].add_run(v)
            run.font.size = Pt(size)
            run.bold = i == 0
    P("", after=2)


def figure(path, caption, width=3.3):
    doc.add_picture(str(path), width=Inches(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    P(caption, size=8, align=WD_ALIGN_PARAGRAPH.JUSTIFY)


# ------------------------------------------------------------------ title block (one column)
P("First-Player Advantage and Balancing Rules in Multi-Board Pattern-Completion Games: "
  "A Large-Scale Simulation Study", size=20, align=WD_ALIGN_PARAGRAPH.CENTER, after=8)
P("Yagya Mishra, Sharmistha Majhi, Akshaj Mahajan, Dr. A. Prabhu Chakkaravarthy", size=11,
  align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
P("Department of Networking and Communications, SRM Institute of Science and Technology, "
  "Kattankulathur, India [author order and corresponding author: TO CONFIRM]", italic=True, size=9,
  align=WD_ALIGN_PARAGRAPH.CENTER, after=6)

body = doc.add_section(WD_SECTION.CONTINUOUS)
set_cols(body, 2)

# ------------------------------------------------------------------ abstract
P("**Abstract**—In two-player games with alternating moves, the player who moves first often wins more often. "
  "Balancing rules such as komi, the swap rule and Connect6's two-stone turns exist, but their effect is rarely measured "
  "with large controlled experiments. We study PentaProtocol, a competitive game on 5×5, 6×6 and 7×7 boards that is won "
  "by completing a shape or a line, or by a connected chain on a full board. Using the game's production rule engine and "
  "alpha-beta bots, we ran 71,046 self-play games across 24 conditions with paired seeds. Under the live rules the first "
  "player wins 64.6% [62.1, 67.0] to 88.5% [87.0, 89.9] of decisive games, depending on board and bot. After a centre "
  "opening, letting the opponent choose two consecutive moves instead of one cuts the first player's win rate by 47.4 to "
  "48.3 percentage points on 5×5, to about even, and by 20.8 to 29.3 points on 7×7, where the second player becomes the "
  "favourite (all Holm p < 0.001). Over all possible pairs of moves, the opponent does best with both stones "
  "next to the centre. The overall advantage "
  "remains, because the first player can open elsewhere. Blocking the centre lowers the first player's win rate by 19.2 to "
  "21.3 points on 5×5; on 7×7 it mostly turns wins into draws. In the 7×7 Mindbreaker game, a one-sided ban of two shapes does "
  "not offset the extra-move token given in return: a token holder who moves first wins 69.2 to 87.6% of decisive games.", size=9)
P("**Index Terms**—first-player advantage, game balance, connection games, self-play simulation, "
  "alpha-beta search, game design.", size=9, after=8)

# ------------------------------------------------------------------ I intro
H("I. Introduction")
P("In a competitive game a structural edge for one seat undermines the fairness that ranked play depends "
  "on. In alternating-move games the first player typically holds such an edge. Several games are solved "
  "as first-player wins: Go-Moku on a 15×15 board [1], Connect-Four [2], and others surveyed in [2]; checkers "
  "is a draw [3]. Proof-number search [4] and related techniques made these results possible.")
P("Designers counter the edge with balancing rules: komi points for the second player in Go [5], [6], the "
  "swap (pie) rule in Hex [7], [8], opening restrictions in Renju [9], and the Connect6 schedule in which the "
  "first player places one stone and every later turn places two [10], [11]. These rules are widely used, "
  "but their effect is seldom measured with large, controlled simulations, and none has been evaluated for "
  "multi-board pattern-completion games where a game can end by a shape, a line or a chain.")
P("PentaProtocol is such a game. On its odd boards a first move on the centre cell gives the opponent two "
  "consecutive moves, a rule close in spirit to Connect6 but applied only to the centre. A pre-game "
  "\"breaker\" can instead block the centre or ban patterns. This paper asks:")
for q in [
    "**RQ1:** How large is the first-player advantage on each board under the live rules? We expect a "
    "clear advantage on every board, as in the solved k-in-a-row games [1], [2].",
    "**RQ2:** When the first player opens on the centre, does the 2-turn penalty reduce the advantage? We "
    "expect yes, since Connect6's extra stone is designed to offset the first move [10].",
    "**RQ3:** Does blocking the centre for the whole game reduce the advantage? We expect a reduction, "
    "because the most connected cell is removed.",
    "**RQ4:** How do pattern bans change the balance on 7×7, in the live Mindbreaker game, where the ban of two shapes is "
    "one-sided and the banned player receives an extra-move token, and in a control where the ban applies to both players? We "
    "expect a small effect for the control, since fewer winning shapes make threats rarer.",
    "**RQ5:** Does the advantage grow with bot strength? Solved-game results [1], [2] suggest that stronger "
    "play exposes more of a theoretical first-player win.",
]:
    P("• " + q)
P("Robustness is checked by changing the number of random opening moves (K = 2 vs K = 4).")
P("Contributions: (1) a reproducible, paired simulation framework that runs the production rule engine and "
  "bots in-process; (2) measurements of first-player advantage on three board sizes at two bot strengths; "
  "(3) paired tests of three balancing rules, including a centre-specific penalty compared with Connect6's "
  "logic.")

# ------------------------------------------------------------------ II related
H("II. Related Work")
H("A. Solved games and first-player advantage", 2)
P("Shannon framed game playing as search [12]. Van den Herik et al. survey solved games and their "
  "outcomes [2]; Go-Moku was shown to be a first-player win by threat-space and proof-number search [1], [4]; "
  "Connect-Four is a first-player win [2], [13]; Renju was solved for Black despite its restrictions [9]; "
  "checkers is a draw [3]. Such proofs exist only for small or highly structured games, which motivates "
  "empirical measurement for new designs.")
H("B. Balancing rules", 2)
P("Komi compensates the second player in Go and is used by modern Go programs [5], [6]. The swap rule "
  "lets the second player take over the first move in Hex, removing any incentive to play the strongest "
  "opening [7], [8]. Renju restricts the first player's moves [9]. Connect6 gives each player two stones "
  "per turn after a one-stone first move, so each side is always one stone ahead or level after its own "
  "turn [10], [11]. PentaProtocol's penalty grants two consecutive moves only after a centre opening, a "
  "targeted version of the same idea.")
H("C. Simulation and AI-based balance evaluation", 2)
P("Jaffe et al. measure balance by restricting one agent's play and comparing win rates [14]. De Mesentier "
  "Silva et al. use AI agents to playtest a commercial board game and expose dominant strategies [15]. "
  "Hom and Marks evolve rule sets toward balanced outcomes [16], Browne and Maire evolve whole games and "
  "score them with self-play [17], and the Ludii system provides general game descriptions with balance "
  "metrics computed from self-play [18], [19].")
H("D. Game-playing algorithms", 2)
P("Our bots use alpha-beta search [20] with iterative deepening. Monte Carlo tree search [21] and deep "
  "reinforcement learning [6], [22] are the main alternatives and are left for future work.")

# ------------------------------------------------------------------ III game
H("III. The Game")
P("Two players alternately place one stone per move. A move wins immediately if it completes an active "
  "structural pattern (a fixed shape, in any rotation or reflection) or a straight or diagonal line of the "
  "board's length. If the board fills with no such win, the game is resolved by connected chains: a player "
  "with a simple path of 10 / 15 / 20 king-adjacent stones (5×5 / 6×6 / 7×7) wins; if both or neither have "
  "one, the game is a draw. Table I summarises the rules as implemented in the server code.")
table([["Board", "Shape patterns", "Line", "Chain (full board)", "Centre"],
       ["5×5", "V, L, ZZ-5, T (3 of 4 drawn per game)", "5", "10", "C3"],
       ["6×6", "ZZ, T, L, Y, A (all)", "6", "15", "none"],
       ["7×7", "Y, L, V, C, zigzag, T (all)", "7", "20", "D4"]],
      "TABLE I. Win conditions per board (from the server rule engine).", size=7)
P("**Centre rule.** On 5×5 and 7×7, if the first move of a game is on the centre, the opponent then makes "
  "two consecutive moves, after which alternation resumes. 6×6 has no single centre cell, so the rule does "
  "not apply (Fig. 1). **Breakers.** Before some games of a ranked match a coin toss lets a player block the "
  "centre. In the 7×7 \"Mindbreaker\" game a toss winner who takes the ban removes two shapes from the opponent's win "
  "pool only; the shapes still win for the banning player, and the opponent is not told which they are. In return the "
  "opponent receives a token for two consecutive moves on any one turn and chooses who moves first. The centre rule is "
  "off in that game.")
figure(board_figure(), "Fig. 1. The three boards; the grey cell is the centre used by the centre rule.")

# ------------------------------------------------------------------ IV method
H("IV. Method")
P("**Bots.** Both seats always use the same production bot, so the only difference is who moves first. "
  "5×5: the Python engine at Medium (alpha-beta, depth 4) and Hard (iterative deepening to depth 8), 1.0 s "
  "per move. 6×6: the Rust Normal bot (depth 5) and Machine God (depth 8), 1.0 s. 7×7: the Rust Hard bot "
  "(depth 6, 1.0 s) and Danger bot (depth 10/11, 1.5 s). The Rust engine is the committed release build, "
  "imported in-process; no server or network call was made.")
P("**Simulated clock.** The bots stop searching on a time budget, which would make results depend on "
  "machine load. Each bot's clock was replaced by a virtual clock that advances, per clock read, by an amount calibrated for each number of "
  "stones on the board, so a bot does a fixed amount of search per move and every game is exactly reproducible from "
  "its seed. The per-move limit (5 s) is measured on this clock; a separate 60 s real-time guard catches a "
  "stuck bot.")
P("**Random opening.** Deterministic bots would replay one game. The first K = 4 moves (two per player) "
  "are therefore random legal moves drawn from a seeded generator; the bots play the rest. K = 4 rather "
  "than K = 2 was chosen after a pilot because K = 2 could not give 95% unique games at the planned scale.")
P("**Conditions.** Table II lists the conditions. With random openings the first move is the centre in only "
  "about 1 in 25 (5×5) or 1 in 49 (7×7) games, and only those games can differ between FREE and PEN. The penalty tests "
  "therefore force move 1 to the centre. In the main run (FREE-C, PEN-C) the K random moves follow from move 2, so both penalty "
  "moves are random cells; these conditions now serve as a control for the chosen moves described next. The live-rules PEN condition is kept for RQ1 and is played only on its centre-first seeds; "
  "on all other seeds it is move-for-move identical to FREE, which was confirmed for all 247 such pairs played before the change. "
  "This design (v2) replaced the original plan on 19 December 2026, after 1,010 games: B5/B7-PEN were restricted to "
  "centre-first seeds, the -C conditions and the K = 2 check were added, all finished games were kept, and the original "
  "plan is archived with the run.")
P("**Chosen moves and Mindbreaker (design v3).** After the first results we added conditions in which the extra moves are chosen, "
  "not random; they are the basis for RQ2 and RQ4. Chosen reply (FREE-CB, PEN-CB): after the forced centre opening, P2's bot chooses its whole reply, one "
  "stone without and two with the penalty; K = 4 random moves follow, then the bots play. P1 is to move after the opening in "
  "both arms, so the arms differ by one chosen P2 stone. Census (FREE-ALL, PEN-ALL): every possible reply is played "
  "once, with no random moves: all 24 cells and 276 pairs on 5×5 under each of the four pattern sets, and all 48 cells and "
  "1,128 pairs on 7×7. Mindbreaker (B7-MB): the live rules of Section III with two randomly drawn banned shapes. The token "
  "holder moves first (H1) or second (H2), and spends the token on the first turn (E) or saves it (S).")
P("**Bots in Mindbreaker.** The production bots know one pattern set, strict alternation and no token, so a fixed rule layer "
  "surrounds them. The holder's bot believes that all shapes count until it completes one that does not win. A saved token "
  "is spent when two stones complete a win, when two stones are needed to stop two separate threats, or when at most eight cells "
  "are empty. While the token is unused, the banning player's bot blocks two-stone wins. The banning player's bot searches with "
  "all shapes, or with the holder's reduced set once the holder has five or more stones in an open banned shape.")
table([["ID", "Board", "Rule"],
       ["B5/B7-FREE", "5, 7", "centre allowed, no penalty"],
       ["B5/B7-PEN*", "5, 7", "live rules: centre penalty"],
       ["B5/B7-BLOCK", "5, 7", "centre blocked all game"],
       ["B5/B7-FREE-C", "5, 7", "control: centre first, random reply"],
       ["B5/B7-PEN-C", "5, 7", "control: centre first, 2 random replies"],
       ["B6-BASE", "6", "live rules"],
       ["B7-BAN2", "7", "control: 2 random shapes banned for both"],
       ["B5/B7-FREE-CB", "5, 7", "centre first, P2's bot chooses 1 reply"],
       ["B5/B7-PEN-CB", "5, 7", "centre first, P2's bot chooses 2 replies"],
       ["B5/B7-FREE-ALL", "5, 7", "centre first, every single reply"],
       ["B5/B7-PEN-ALL", "5, 7", "centre first, every pair of replies"],
       ["B7-MB-H1E, H1S", "7", "Mindbreaker, holder first; early / saved token"],
       ["B7-MB-H2E, H2S", "7", "Mindbreaker, holder second; early / saved token"]],
      "TABLE II. Experimental conditions. * PEN equals FREE except on centre-first seeds.", size=7)
P("**Paired seeds.** Game i uses the same seed in every condition and strength of a board: the same active "
  "patterns, banned patterns and random opening cells (an occupied or blocked cell is skipped by a fixed rule). "
  "Comparisons are therefore paired.")
P("**Game counts.** The main design has 2,500 games per condition and strength (50,294 in total). All 50,294 "
  "planned games finished. A K = 2 run of 500 games each for "
  "B5-FREE Medium and B6-BASE Normal measures K-sensitivity. No game was aborted or timed out; 8 games in which "
  "a move outlasted the 60 s real-time guard were played again once from the same seed. The follow-up has 20,752 games: "
  "1,000 seeds per chosen-reply and Mindbreaker condition and strength, fixed before the run and equal to the first 1,000 "
  "seeds of the main design, plus the 4,752 census games. In it, 26 games exceeded the real-time guard: 7 "
  "finished when played again once from the same seed, and 19 exceeded it twice while the computer was running slowly; "
  "these were replayed later from the same seeds and all finished normally.")
P("**Statistics.** Per condition: P1/P2/draw rates with 95% Wilson intervals [23], [24], and a binomial "
  "test of P1's share of decisive games against 50%. Comparisons between conditions use the exact McNemar "
  "test [25] on paired P1-win outcomes, the primary test because games are paired; draws count as non-wins "
  "for P1. We also report the difference with draws excluded (paired bootstrap) and with draws as half a win "
  "(paired t-test). Effect sizes are differences in percentage points (pp) with 95% paired CIs (Newcombe's method 10 [28]); the "
  "bootstrap uses 100,000 resamples with a fixed seed. For each comparison the minimum detectable effect (MDE) at 80% "
  "power and unadjusted α = 0.05 is given (Connor's formula for McNemar [29]). All 104 tests, including the K-sensitivity "
  "and strength tests, are corrected together with the Holm method [26]; raw and corrected p-values are reported. The 36 "
  "follow-up tests were added after the main results were known and form a separate Holm family. The census plays every reply "
  "once, so it is described without p-values. Energy was measured with "
  "CodeCarbon [27] in whole-machine mode with the Indian grid intensity.")
P("**Hardware and software.** One laptop (AMD Ryzen AI 9 HX 370, 24 logical CPUs, Windows 11), Python "
  "3.11.9 with numpy 2.4.6, pandas 3.1.2, scipy 1.17.1 and statsmodels 0.15.0; 12 worker processes. The "
  "simulation code, seeds and raw game records are available from the authors.")

# ------------------------------------------------------------------ V results
H("V. Results")
t1 = [r for r in read("table1_results_formatted") if not r[1].endswith("-C") and "BAN2" not in r[1]]
table(t1, "TABLE III. Outcomes per condition and strength. P1 share of decisive = P1 wins / "
      "decisive games (Wilson 95% CI); p: binomial test vs 50%, Holm-corrected. Centre openings are in Table IV.", cols=[0, 1, 2, 3, 4, 5, 6], size=5.5)
H("A. RQ1: first-player advantage under the live rules", 2)
P("The first player wins most decisive games on every board (Table III, Fig. 2). On 5×5 (B5-PEN*) P1 "
  "takes 88.5% [87.0, 89.9] of decisive games with Medium and 86.9% [85.4, 88.3] with Hard. On 6×6 the figures "
  "are 73.6% [71.8, 75.3] (Normal) and 82.0% [80.2, 83.7] (Machine God). On 7×7 they are 79.4% [77.0, 81.6] "
  "(Hard) and 64.6% [62.1, 67.0] (Danger); 7×7 also has the most draws (42.8–53.0% under the live rules). All are significantly "
  "above 50% (Holm p < 0.001). 6×6 has no centre cell and so no two-move penalty; its live rules are the only condition there.")
figure(FIG / "fig2_p1_share.png", "Fig. 2. P1 share of decisive games with 95% Wilson CI. \"Centre, 1 move\" and \"Centre, 2 "
       "moves\": P1 opens on the centre and P2's bot chooses its reply without and with the penalty. Dashed line: 50%.")
H("B. RQ2: the centre penalty", 2)
vr, vt = raw("v3_results"), raw("v3_tests")
def num(x, d=1, sign=False):
    return f"{float(x):{'+' if sign else ''}.{d}f}"
def pv(x):
    return "<0.001" if float(x) < 0.001 else f"{float(x):.3f}"
tt = {(r["test"], r["strength"]): r for r in vt}
rows = [["Board", "Bot", "P2 stones", "P1 / P2 / draw, %", "P1 share of decisive, % [95% CI]", "p vs 50% (Holm)", "Δ P1 win rate, pp [95% CI]"]]
for r in vr:
    if r["condition"].endswith("-CB"):
        b, pen = r["condition"][1], "PEN" in r["condition"]
        q, d = tt[(r["condition"] + ": P1 share vs 50%", r["strength"])], tt[(f"B{b}-PEN-CB - B{b}-FREE-CB (P1 win)", r["strength"])]
        rows.append([f"{b}×{b}", r["strength"].title(), "2 (penalty)" if pen else "1", " / ".join(num(r[k]) for k in ("p1_pct", "p2_pct", "draw_pct")),
                     f"{num(r['share'])} [{num(r['lo'])}, {num(r['hi'])}]", pv(q["p_holm"]),
                     f"{num(d['diff'], 1, True)} [{num(d['lo'], 1, True)}, {num(d['hi'], 1, True)}]" if pen else "–"])
P("**Chosen moves.** When P2's bot chooses the two stones after a centre opening, P1's win rate falls by "
  "48.3 pp [44.9, 51.5] (5×5 Medium), 47.4 pp [44.1, 50.5] (5×5 Hard), 29.3 pp [25.7, 32.8] (7×7 Hard) and 20.8 pp "
  "[17.1, 24.4] (7×7 Danger) compared with one chosen reply, all Holm p < 0.001 (Table IV, Fig. 2). On 5×5 P1's share of decisive games drops to 48.2% [44.4, 52.1] and 52.5% "
  "[49.0, 56.1], neither significantly different from 50%. On 7×7 it drops to 24.2% [20.3, 28.5] and 30.4% [26.6, 34.5]: "
  "the penalty overshoots, and the second player becomes the favourite.")
table(rows, "TABLE IV. Centre opening with a bot-chosen reply (1,000 paired games per row). Δ: two chosen stones minus one, exact "
      "McNemar, Newcombe CI; all four Δ have Holm p < 0.001.", size=5.5)
P("The main run's few natural centre openings agree. On the seeds whose random first move was the centre, the penalty "
  "changed P1's win rate by −55.8 pp [−66.1, −42.4] (5×5 Medium) and −50.5 pp [−61.2, −37.3] (5×5 Hard) over 95 pairs, and "
  "by −30.8 pp [−47.1, −11.6] (7×7 Hard, Holm p = 0.067) and −19.2 pp [−36.9, +0.3] (7×7 Danger) over 52 pairs. In those games P2's "
  "bot makes the first chosen move after the random opening.")
P("**Every possible reply.** The census shows how much the choice matters. Over all pairs of extra stones P1 still wins more "
  "games than P2: 59.1% against 9.8% (5×5 Medium), 69.7% against 9.7% (5×5 Hard), 26.2% against 18.2% (7×7 Hard) and 40.1% against "
  "26.2% (7×7 Danger). When both stones are next to the centre, P2 wins more than P1 in three of the four cases (40.2% "
  "against 24.1%, 39.3% against 25.0%, and 42.9% against 28.6%); the exception is 5×5 Hard (28.6% against 37.5%). "
  "Fig. 3 maps the replies. On 5×5 both bots chose two cells beside the centre (B3 and C2, C2 and C4, or B3 and D3, depending "
  "on the pattern set); on 7×7 the Hard bot chose C4 and D3 and the Danger bot D5 and E5.")
P("**Control: random moves.** If P2's two extra stones fall on random cells instead, the penalty lowers P1's win rate by only 13.4 pp "
  "[10.8, 16.1] (7×7 Hard), 6.6 pp [3.8, 9.4] (7×7 Danger) and 5.5 pp [2.7, 8.2] (5×5 Medium), and not significantly with "
  "5×5 Hard (−1.2 pp [−3.7, +1.4]; Table V). The rule therefore depends on the second player using the moves well.")
figure(FIG / "fig3_reply_map.png", "Fig. 3. Every possible two-move reply to a centre opening. Number and shade: P2 win rate (%) over all "
       "pairs that contain the cell (92 games per cell on 5×5, 47 on 7×7). Outlined: cells P2's bot chose in Table IV.")
H("C. RQ3: the blocked centre", 2)
P("Blocking the centre lowers P1's win rate on 5×5 by 21.3 pp [18.8, 23.7] (Medium) and 19.2 pp "
  "[17.0, 21.5] (Hard), both Holm p < 0.001 (Table V), and also with draws excluded (−13.9 and −10.6 pp). On 7×7 the "
  "drop is 6.6 pp [4.2, 9.1] (Hard) and 7.1 pp [4.6, 9.6] (Danger), both Holm p < 0.001, but with "
  "draws excluded the Danger effect reverses to +6.0 pp [+2.5, +9.5] (Holm p = 0.011): on 7×7 the block mainly "
  "converts P1 wins into draws (draws rise from 42.6% to 57.4% with Danger).")
t2 = read("table2_paired_formatted")
t2 = [t2[0]] + [r for r in t2 if r[0] == "RQ3"] + [["Control, RQ2" if "main" in r[0] else "Control, RQ4"] + r[1:]
                                                   for r in t2 if "(main)" in r[0] or r[0] == "RQ4"]
table(t2, "TABLE V. Paired comparisons of the main run (A − B); controls use random moves or a ban for both players. Δ: P1 win rate, draws as non-wins (primary, exact McNemar, "
      "Newcombe CI); MDE: 80% power; Holm over 104 tests.", cols=[0, 1, 2, 3, 4, 5, 7, 8, 9], size=5.5)
H("D. RQ4: pattern bans and the Mindbreaker game", 2)
names = {"H1E": "first, early", "H1S": "first, saved", "H2E": "second, early", "H2S": "second, saved"}
rows = [["Holder plays, token", "Bot", "Holder / banner / draw, %", "Holder share of decisive, % [95% CI]", "p vs 50% (Holm)", "Δ P1 win rate vs B7-FREE, pp [95% CI]", "p (Holm)"]]
for r in vr:
    if "-MB-" in r["condition"]:
        q, d = tt[(r["condition"] + ": holder share vs 50%", r["strength"])], tt[(r["condition"] + " - B7-FREE (P1 win)", r["strength"])]
        rows.append([names[r["condition"][-3:]], r["strength"].title(), " / ".join(num(r[k]) for k in ("holder_pct", "banner_pct", "draw_pct")),
                     f"{num(r['holder_share'])} [{num(r['hlo'])}, {num(r['hhi'])}]", pv(q["p_holm"]),
                     f"{num(d['diff'], 1, True)} [{num(d['lo'], 1, True)}, {num(d['hi'], 1, True)}]", pv(d["p_holm"])])
P("**Mindbreaker.** Under the live rules the token outweighs the ban (Table VI, Fig. 4). A token holder who moves first wins 86.1–87.6% of decisive "
  "games with the Hard bot and 69.2–70.0% with Danger. Since the token holder also chooses who moves first, this is the "
  "relevant case, and the player who bans is the underdog. Moving second, the holder still wins 79.3% [75.7, 82.5] with Hard if the token is spent "
  "at once, but only 30.0% [26.0, 34.5] if it is saved; with Danger neither case differs significantly from 50%. The best "
  "timing depends on the bot: for a holder who moves first, spending the token at once is better with Hard (+8.6 pp [4.0, 13.1], "
  "Holm p = 0.002) and saving it is better with Danger (−8.2 pp [−12.6, −3.7], Holm p = 0.003).")
table(rows, "TABLE VI. Mindbreaker game (1,000 games per row). Holder: the player whose two shapes are banned and who has the token; "
      "banner: the other player.", size=5.5)
P("**Control: ban for both players.** Against the live 7×7 rules, a ban of two shapes for both players, with no token, changes P1's win rate by −1.8 pp [−4.4, +0.7] (Hard) and "
  "−2.6 pp [−5.1, −0.1] (Danger, raw p = 0.049); neither is significant after Holm correction (p = 1.000 "
  "and 0.731).")
figure(FIG / "fig4_mindbreaker.png", "Fig. 4. Mindbreaker: share of decisive games won by the player with the two-move token, whose two "
       "shapes are banned (95% Wilson CI). Dashed line: 50%.")
P("**How games end.** After a centre opening on 5×5, the second chosen move cuts wins by shape from 62.0% to 29.7% of games (Medium) and "
  "from 75.2% to 47.6% (Hard; Fig. 5). On 7×7 most wins are by chain in every condition shown.")
figure(FIG / "fig5_win_types.png", "Fig. 5. How games end. Centre, 1 or 2 moves: P2's bot chooses the reply. Mindbreaker: the token holder moves "
       "first and spends the token at once.")
H("E. RQ5: bot strength", 2)
P("The effect of strength depends on the board (Fig. 6). On 5×5 the stronger bot raises P1's win rate in "
  "FREE by 7.0 pp [5.1, 8.8] and in BLOCK by 9.0 pp [6.5, 11.5] (Holm p < 0.001). On 7×7 FREE there is no "
  "change (−0.6 pp [−3.2, +1.9]). After a centre opening with two chosen replies, P1 wins more often with the stronger bot "
  "on both boards (39.3% against 31.0% on 5×5, 15.8% against 10.1% on 7×7), a difference that was not tested. On 6×6 Machine God lowers P1's win rate by 11.8 pp [9.7, 13.8], "
  "mostly through more draws (25.1% vs 0.4%), while P1's share of decisive games rises from 73.6% to 82.0%.")
figure(FIG / "fig6_strength.png", "Fig. 6. P1 win rate at the lower and higher bot strength (95% Wilson CI); conditions as in Fig. 2.")
H("F. Robustness: number of random opening moves", 2)
t3 = read("table3_k_sensitivity_formatted")
table(t3, "TABLE VII. K-sensitivity (K = 2 − K = 4), paired by seed; exact McNemar, Holm.", cols=[0, 1, 2, 3, 4, 5],
      size=6)
P("For B5-FREE Medium, K = 2 and K = 4 differ by +2.2 pp [−2.8, +7.2] (not significant). For B6-BASE Normal "
  "the difference is +11.6 pp [7.1, 16.1] (Holm p < 0.001): fewer random moves give P1 a larger edge, so "
  "random openings dilute the advantage and the K = 4 figures should be read as lower bounds (Table VII).")
P("**Energy.** The tracked part of the simulations (32.7 h) used 2.592 kWh, corresponding to 1.737 kg "
  "CO2e (Table VIII).")
t4 = read("table4_energy_formatted")
with open(ROOT / "sim2" / "results" / "carbon" / "emissions.csv", encoding="utf-8") as fh:
    e = [r for r in csv.DictReader(fh) if r["project_name"] == "run_v3"]
v3 = [sum(float(r[k]) for r in e) for k in ("duration", "energy_consumed", "emissions")]
v3[0] /= 3600
tot = [float(t4[-1][i]) + v for i, v in zip((2, 3, 7), v3)]
assert [round(tot[0], 1), round(tot[1], 3), round(tot[2], 3)] == [32.7, 2.592, 1.737], tot
t4 = [[r[i] for i in (0, 2, 3, 7)] for r in t4[:-1]] + [["Follow-up run (v3)", f"{v3[0]:.2f}", f"{v3[1]:.3f}", f"{v3[2]:.3f}"],
                                                      ["Total", f"{tot[0]:.2f}", f"{tot[1]:.3f}", f"{tot[2]:.3f}"]]
table(t4, "TABLE VIII. Energy and emissions measured by CodeCarbon.", size=6.5)

# ------------------------------------------------------------------ VI discussion
H("VI. Discussion")
P("The game has a strong first-player edge on all three boards, comparable in direction to the solved "
  "k-in-a-row games [1], [2]. The centre penalty is a strong rule when the second player uses it well, in line with "
  "Connect6's logic that an extra stone offsets the tempo of the first move [10]. On 5×5 two chosen stones bring a "
  "centre-opened game close to even. On 7×7 they do more than that, and opening on the centre becomes a mistake for the first "
  "player. With randomly placed stones much of this effect disappears, so a balancing rule of this kind should be "
  "tested with players who choose their compensation.")
P("The penalty does not remove the first-player advantage from the game as a whole, because it applies only to one opening cell. "
  "In the live-rules condition most games open elsewhere, and there P1 keeps its advantage. In effect the rule works as a "
  "deterrent: it takes away the centre as a free opening rather than equalising the game.")
P("Blocking the centre reduces P1's wins on both odd boards, but on 7×7 it does so by creating draws rather "
  "than second-player wins. For a designer this means the block makes 7×7 games more drawish, not more even. "
  "Banning two patterns for both players on 7×7 has no significant effect; the MDE (about 3.6 pp) bounds "
  "how large an effect could have been missed.")
P("In the Mindbreaker game the compensation is worth more than the ban. A toss loser who takes the first move and the "
  "token is a clear favourite, so for these bots the toss winner's ban is the weaker side of the trade. The simulation "
  "does not separate the ban from the token, so it cannot say how much each contributes. Possible adjustments are to ban more "
  "shapes, or to let the banning player choose who moves first; neither was tested.")
P("For a designer, the data support the centre penalty on 5×5. On 7×7 a weaker penalty may be closer to fair for "
  "centre openings. To lower the overall advantage a rule must also cover openings away from the centre, as the swap rule "
  "does [7], [8].")

# ------------------------------------------------------------------ VII threats
H("VII. Threats to Validity")
for t in [
    "**Imperfect players.** The bots are depth-limited alpha-beta searchers, not perfect players; results "
    "describe play at their strength only.",
    "**Random openings** (K = 4) dilute the advantage; Table VII shows the size of this effect differs by board.",
    "**Double turn not modelled by the bots.** All bots assume strict alternation in their search. A bot that places two stones "
    "chooses them one after the other, each as the best single move, not as the best pair. A stronger pair may exist, so "
    "the measured effect of the penalty and the token may be too small.",
    "**Few distinct chosen replies.** The bots are deterministic, so the chosen reply is the same pair in every game with the "
    "same bot and pattern set (one pair per bot on 7×7). Variety comes from the four random moves after it. The census "
    "covers all pairs, but plays each only once per pattern set and bot.",
    "**Centre block.** The bots were not written for a whole-game block; a wrapper presents the blocked cell "
    "as occupied, which biases both seats equally.",
    "**Mindbreaker rules of play.** The banned shapes are drawn at random, not chosen by a player, and the rule layer around the bots "
    "(token timing, defence against the token) is ours. Other policies could change these results. The other breakers and the "
    "case where the toss winner takes the token are not simulated.",
    "**6×6** has no centre, so the centre rules cannot be tested there. Its Timebreaker game (a shortened clock or a hidden trap "
    "cell) was not simulated.",
    "**Simulated clock.** Search effort per move is fixed by calibration on one machine, which approximates "
    "but does not equal the live time budgets.",
    "**Design change during the run.** The plan was amended after 1,010 games (design v2, Section IV); finished games "
    "were kept, and the removed PEN games were exact copies of FREE games. The follow-up (design v3) was planned after the main "
    "results were known.",
    "**Single implementation.** One engine build on one machine.",
]:
    P("• " + t)

# ------------------------------------------------------------------ VIII conclusion
H("VIII. Conclusion and Future Work")
P("RQ1: the first player wins 64.6–88.5% of decisive games under the live rules. RQ2: after a centre opening, two chosen "
  "extra moves lower the first player's win rate by 47–48 pp on 5×5, to about even, and by 21–29 pp on 7×7, where the second "
  "player becomes the favourite; the advantage remains for other openings. "
  "RQ3: blocking the centre lowers P1's win rate by about 19–21 pp on 5×5, and on 7×7 it mainly adds draws. "
  "RQ4: banning two patterns for both players has no significant effect, and in the Mindbreaker game the extra-move token outweighs the "
  "one-sided ban. RQ5: the advantage grows with strength on 5×5 but not "
  "on 7×7 FREE. Next steps: validate against live ranked-match data, add bots that search double moves, add MCTS-based "
  "bots, and tune the size of the penalty.")

# ------------------------------------------------------------------ declarations
H("Declarations")
for d in [
    "**Data and code availability:** simulation code, seeds and raw game records are in the project "
    "files and will be shared on request [TO CONFIRM: public archive].",
    "**Competing interests:** Yagya Mishra develops PentaProtocol, a commercial game.",
    "**Use of generative AI:** an AI coding assistant (Claude, Anthropic) was used to write simulation and "
    "analysis code and to draft text; all results come from the code's outputs and were checked by the authors.",
    "**Funding:** none.",
    "**Author contributions (CRediT):** [TO CONFIRM with the team].",
]:
    P(d, size=9)

# ------------------------------------------------------------------ references
H("References")
refs = [
    "L. V. Allis, H. J. van den Herik, and M. P. H. Huntjens, \"Go-Moku solved by new search techniques,\" Comput. Intell., vol. 12, no. 1, pp. 7–23, 1996, doi: 10.1111/j.1467-8640.1996.tb00250.x.",
    "H. J. van den Herik, J. W. H. M. Uiterwijk, and J. van Rijswijck, \"Games solved: Now and in the future,\" Artif. Intell., vol. 134, no. 1–2, pp. 277–311, 2002, doi: 10.1016/S0004-3702(01)00152-7.",
    "J. Schaeffer et al., \"Checkers is solved,\" Science, vol. 317, no. 5844, pp. 1518–1522, 2007, doi: 10.1126/science.1144079.",
    "L. V. Allis, M. van der Meulen, and H. J. van den Herik, \"Proof-number search,\" Artif. Intell., vol. 66, no. 1, pp. 91–124, 1994, doi: 10.1016/0004-3702(94)90004-3.",
    "M. Müller, \"Computer Go,\" Artif. Intell., vol. 134, no. 1–2, pp. 145–179, 2002, doi: 10.1016/S0004-3702(01)00121-7.",
    "D. Silver et al., \"Mastering the game of Go with deep neural networks and tree search,\" Nature, vol. 529, pp. 484–489, 2016, doi: 10.1038/nature16961.",
    "R. B. Hayward and B. Toft, Hex, Inside and Out: The Full Story. Boca Raton, FL, USA: CRC Press, 2019, doi: 10.1201/9780429031960.",
    "B. Arneson, R. B. Hayward, and P. Henderson, \"Monte Carlo tree search in Hex,\" IEEE Trans. Comput. Intell. AI Games, vol. 2, no. 4, pp. 251–258, 2010, doi: 10.1109/TCIAIG.2010.2067212.",
    "J. Wágner and I. Virág, \"Solving Renju,\" ICGA J., vol. 24, no. 1, pp. 30–35, 2001, doi: 10.3233/ICG-2001-24104.",
    "I.-C. Wu and D.-Y. Huang, \"A new family of k-in-a-row games,\" in Advances in Computer Games (LNCS 4250). Berlin, Germany: Springer, 2006, pp. 180–194, doi: 10.1007/11922155_14.",
    "I.-C. Wu, D.-Y. Huang, and H.-C. Chang, \"Connect6,\" ICGA J., vol. 28, no. 4, pp. 235–242, 2005, doi: 10.3233/ICG-2005-28405.",
    "C. E. Shannon, \"Programming a computer for playing chess,\" Phil. Mag., vol. 41, no. 314, pp. 256–275, 1950, doi: 10.1080/14786445008521796.",
    "S. Edelkamp and P. Kissmann, \"Symbolic classification of general two-player games,\" in KI 2008: Advances in Artificial Intelligence (LNCS 5243). Berlin, Germany: Springer, 2008, pp. 185–192, doi: 10.1007/978-3-540-85845-4_23.",
    "A. Jaffe, A. Miller, E. Andersen, Y.-E. Liu, A. Karlin, and Z. Popović, \"Evaluating competitive game balance with restricted play,\" in Proc. AAAI Conf. Artif. Intell. Interact. Digit. Entertain. (AIIDE), vol. 8, no. 1, 2012, pp. 26–31, doi: 10.1609/aiide.v8i1.12513.",
    "F. de Mesentier Silva, S. Lee, J. Togelius, and A. Nealen, \"AI-based playtesting of contemporary board games,\" in Proc. 12th Int. Conf. Found. Digit. Games (FDG), 2017, Art. no. 13, doi: 10.1145/3102071.3102105.",
    "V. Hom and J. Marks, \"Automatic design of balanced board games,\" in Proc. AAAI Conf. Artif. Intell. Interact. Digit. Entertain. (AIIDE), vol. 3, no. 1, 2007, pp. 25–30, doi: 10.1609/aiide.v3i1.18777.",
    "C. Browne and F. Maire, \"Evolutionary game design,\" IEEE Trans. Comput. Intell. AI Games, vol. 2, no. 1, pp. 1–16, 2010, doi: 10.1109/TCIAIG.2010.2041928.",
    "É. Piette, D. J. N. J. Soemers, M. Stephenson, C. F. Sironi, M. H. M. Winands, and C. Browne, \"Ludii – The ludemic general game system,\" in Proc. 24th Eur. Conf. Artif. Intell. (ECAI), 2020, pp. 411–418, doi: 10.3233/FAIA200120.",
    "M. Stephenson, É. Piette, D. J. N. J. Soemers, and C. Browne, \"An overview of the Ludii general game system,\" in Proc. IEEE Conf. Games (CoG), 2019, doi: 10.1109/CIG.2019.8847949.",
    "D. E. Knuth and R. W. Moore, \"An analysis of alpha-beta pruning,\" Artif. Intell., vol. 6, no. 4, pp. 293–326, 1975, doi: 10.1016/0004-3702(75)90019-3.",
    "C. B. Browne et al., \"A survey of Monte Carlo tree search methods,\" IEEE Trans. Comput. Intell. AI Games, vol. 4, no. 1, pp. 1–43, 2012, doi: 10.1109/TCIAIG.2012.2186810.",
    "D. Silver et al., \"A general reinforcement learning algorithm that masters chess, shogi, and Go through self-play,\" Science, vol. 362, no. 6419, pp. 1140–1144, 2018, doi: 10.1126/science.aar6404.",
    "E. B. Wilson, \"Probable inference, the law of succession, and statistical inference,\" J. Amer. Statist. Assoc., vol. 22, no. 158, pp. 209–212, 1927, doi: 10.1080/01621459.1927.10502953.",
    "A. Agresti and B. A. Coull, \"Approximate is better than 'exact' for interval estimation of binomial proportions,\" Amer. Statist., vol. 52, no. 2, pp. 119–126, 1998, doi: 10.1080/00031305.1998.10480550.",
    "Q. McNemar, \"Note on the sampling error of the difference between correlated proportions or percentages,\" Psychometrika, vol. 12, no. 2, pp. 153–157, 1947, doi: 10.1007/BF02295996.",
    "S. Holm, \"A simple sequentially rejective multiple test procedure,\" Scand. J. Statist., vol. 6, no. 2, pp. 65–70, 1979. [Online]. Available: https://www.jstor.org/stable/4615733",
    "B. Courty et al., \"CodeCarbon: Estimate and track carbon emissions from computing,\" Zenodo, software, 2026, doi: 10.5281/zenodo.24450096.",
    "R. G. Newcombe, \"Improved confidence intervals for the difference between binomial proportions based on paired data,\" Statist. Med., vol. 17, no. 22, pp. 2635–2650, 1998, doi: 10.1002/(SICI)1097-0258(19981130)17:22<2635::AID-SIM954>3.0.CO;2-C.",
    "R. J. Connor, \"Sample size for testing differences in proportions for the paired-sample design,\" Biometrics, vol. 43, no. 1, pp. 207–211, 1987, doi: 10.2307/2531961.",
]
for i, r in enumerate(refs, 1):
    P(f"[{i}] {r}", size=7.5, align=WD_ALIGN_PARAGRAPH.LEFT, after=1)

doc.save(OUT)
print(OUT)
