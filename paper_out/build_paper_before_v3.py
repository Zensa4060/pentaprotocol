"""Build the IEEE-style two-column draft from the analysis outputs in this folder."""
import csv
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


def table(rows, caption, cols=None, size=6.5):
    P(caption, size=8, align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    if cols:
        rows = [[r[i] for i in cols] for r in rows]
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            cell = t.cell(i, j)
            cell.text = ""
            run = cell.paragraphs[0].add_run(v.strip())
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
P("**Abstract**—In two-player games with alternating moves, the player who moves first often wins more "
  "often, and several classic games are known to be first-player wins under perfect play. Balancing rules "
  "such as komi, the swap rule and Connect6's one-then-two stone schedule exist, but they are rarely "
  "measured with large controlled experiments, and no study has measured a centre-specific penalty or how "
  "the advantage changes with board size and player strength. We study PentaProtocol, a competitive game "
  "played on 5×5, 6×6 and 7×7 boards in which a game is won by completing a shape pattern or a line, or by a "
  "connected chain on a full board. Using the production alpha-beta bots in bot-versus-bot self-play on the "
  "game's own rule engine, we ran 50,294 games across 12 conditions and two bot strengths per "
  "board, with seeded random openings and paired seeds. Under the live rules the first player wins 64.6% "
  "[62.1, 67.0] to 88.5% [87.0, 89.9] of decisive games, depending on board and bot. When the first move is "
  "on the centre, the 2-turn penalty cuts the first player's win rate on 7×7 by 13.4 percentage points "
  "[10.8, 16.1] with the Hard bot and 6.6 points with the Danger bot (both Holm p < 0.001); on 5×5 the cut "
  "is 5.5 points with the Medium bot and not significant with the Hard bot. Blocking the centre "
  "lowers the first player's win rate by 19.2 to 21.3 points on 5×5; on 7×7 it mostly turns wins into draws. "
  "Two banned patterns on 7×7 show no significant effect. The centre rules reduce, but do not remove, the "
  "first-player advantage.", size=9)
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
    "**RQ4:** Do two banned patterns change the advantage on 7×7? We expect a small reduction, since fewer "
    "winning shapes make threats rarer.",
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
  "centre or, on 7×7 (\"Mindbreaker\"), ban patterns from the win pool.")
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
  "about 1 in 25 (5×5) or 1 in 49 (7×7) games, and only those games can differ between FREE and PEN. The main "
  "penalty test therefore forces move 1 to the centre and compares FREE-C with PEN-C; the K random moves follow "
  "from move 2. The live-rules PEN condition is kept for RQ1 and is played only on its centre-first seeds; "
  "on all other seeds it is move-for-move identical to FREE, which was confirmed for all 247 such pairs played before the change. "
  "This design (v2) replaced the original plan on 19 December 2026, after 1,010 games: B5/B7-PEN were restricted to "
  "centre-first seeds, the -C conditions and the K = 2 check were added, all finished games were kept, and the original "
  "plan is archived with the run.")
table([["ID", "Board", "Rule"],
       ["B5/B7-FREE", "5, 7", "centre allowed, no penalty"],
       ["B5/B7-PEN*", "5, 7", "live rules: centre penalty"],
       ["B5/B7-BLOCK", "5, 7", "centre blocked all game"],
       ["B5/B7-FREE-C", "5, 7", "move 1 on centre, no penalty"],
       ["B5/B7-PEN-C", "5, 7", "move 1 on centre, penalty"],
       ["B6-BASE", "6", "live rules"],
       ["B7-BAN2", "7", "live rules + 2 random shapes banned"]],
      "TABLE II. Experimental conditions. * PEN equals FREE except on centre-first seeds.", size=7)
P("**Paired seeds.** Game i uses the same seed in every condition and strength of a board: the same active "
  "patterns, banned patterns and random opening cells (an occupied or blocked cell is skipped by a fixed rule). "
  "Comparisons are therefore paired.")
P("**Game counts.** The design has 2,500 games per condition and strength (50,294 in total). All 50,294 "
  "planned games finished. A K = 2 run of 500 games each for "
  "B5-FREE Medium and B6-BASE Normal measures K-sensitivity. No game was aborted or timed out; 8 games in which "
  "a move outlasted the 60 s real-time guard were played again once from the same seed.")
P("**Statistics.** Per condition: P1/P2/draw rates with 95% Wilson intervals [23], [24], and a binomial "
  "test of P1's share of decisive games against 50%. Comparisons between conditions use the exact McNemar "
  "test [25] on paired P1-win outcomes, the primary test because games are paired; draws count as non-wins "
  "for P1. We also report the difference with draws excluded (paired bootstrap) and with draws as half a win "
  "(paired t-test). Effect sizes are differences in percentage points (pp) with 95% paired CIs (Newcombe's method 10 [28]); the "
  "bootstrap uses 100,000 resamples with a fixed seed. For each comparison the minimum detectable effect (MDE) at 80% "
  "power and unadjusted α = 0.05 is given (Connor's formula for McNemar [29]). All 104 tests, including the K-sensitivity "
  "and strength tests, are corrected together with the Holm method [26]; raw and corrected p-values are reported. Energy was measured with "
  "CodeCarbon [27] in whole-machine mode with the Indian grid intensity.")
P("**Hardware and software.** One laptop (AMD Ryzen AI 9 HX 370, 24 logical CPUs, Windows 11), Python "
  "3.11.9 with numpy 2.4.6, pandas 3.1.2, scipy 1.17.1 and statsmodels 0.15.0; 12 worker processes. The "
  "simulation code and seeds are kept in the project repository; the raw game records are available from the authors.")

# ------------------------------------------------------------------ V results
H("V. Results")
t1 = read("table1_results_formatted")
table(t1, "TABLE III. Outcomes per condition and strength. P1 share of decisive = P1 wins / "
      "decisive games (Wilson 95% CI); p: binomial test vs 50%, Holm-corrected.", cols=[0, 1, 2, 3, 4, 5, 6], size=5.5)
H("A. RQ1: first-player advantage under the live rules", 2)
P("The first player wins most decisive games on every board (Table III, Fig. 2). On 5×5 (B5-PEN*) P1 "
  "takes 88.5% [87.0, 89.9] of decisive games with Medium and 86.9% [85.4, 88.3] with Hard. On 6×6 the figures "
  "are 73.6% [71.8, 75.3] (Normal) and 82.0% [80.2, 83.7] (Machine God). On 7×7 they are 79.4% [77.0, 81.6] "
  "(Hard) and 64.6% [62.1, 67.0] (Danger); 7×7 also has the most draws (42.8–53.0% under the live rules). All are significantly "
  "above 50% (Holm p < 0.001).")
figure(FIG / "fig1_p1_win_rate.png", "Fig. 2. P1 win rate with 95% Wilson CI per condition and strength "
       "dashed line at 50%.")
t2 = [r for r in read("table2_paired_formatted") if "secondary" not in r[0]]
table(t2, "TABLE IV. Paired comparisons (A − B). Δ: P1 win rate, draws as non-wins (primary, exact McNemar, "
      "Newcombe CI); MDE: 80% power; Holm over 104 tests.", cols=[0, 1, 2, 3, 4, 5, 7, 8, 9], size=5.5)
H("B. RQ2: the centre penalty", 2)
P("On 7×7 the penalty clearly helps the second player: with the Hard bot P1's win rate falls by 13.4 pp "
  "[10.8, 16.1] (Holm p < 0.001; Table IV), and P1's share of decisive games drops from 80.8% to 57.8% "
  "[54.9, 60.7], still significantly above 50%. With the Danger bot the drop is 6.6 pp [3.8, 9.4] "
  "(Holm p < 0.001). On 5×5 the effect is smaller: −5.5 pp [−8.2, −2.7] with Medium (Holm p = 0.002) and "
  "−1.2 pp [−3.7, +1.4] with Hard (Holm p = 1.000), the latter below the MDE of 3.7 pp.")
H("C. RQ3: the blocked centre", 2)
P("Blocking the centre lowers P1's win rate on 5×5 by 21.3 pp [18.8, 23.7] (Medium) and 19.2 pp "
  "[17.0, 21.5] (Hard), both Holm p < 0.001, and also with draws excluded (−13.9 and −10.6 pp). On 7×7 the "
  "drop is 6.6 pp [4.2, 9.1] (Hard) and 7.1 pp [4.6, 9.6] (Danger), both Holm p < 0.001, but with "
  "draws excluded the Danger effect reverses to +6.0 pp [+2.5, +9.5] (Holm p = 0.011): on 7×7 the block mainly "
  "converts P1 wins into draws (draws rise from 42.6% to 57.4% with Danger).")
H("D. RQ4: two banned patterns", 2)
P("Against the live 7×7 rules, banning two shapes changes P1's win rate by −1.8 pp [−4.4, +0.7] (Hard) and "
  "−2.6 pp [−5.1, −0.1] (Danger, raw p = 0.049); neither is significant after Holm correction (p = 1.000 "
  "and 0.731).")
figure(FIG / "fig2_win_types.png", "Fig. 3. Share of wins by type (pattern, line, chain) per condition.")
H("E. RQ5: bot strength", 2)
P("The effect of strength depends on the board (Fig. 4). On 5×5 the stronger bot raises P1's win rate in "
  "FREE by 7.0 pp [5.1, 8.8] and in BLOCK by 9.0 pp [6.5, 11.5] (Holm p < 0.001). On 7×7 FREE there is no "
  "change (−0.6 pp [−3.2, +1.9]), while PEN-C rises by 12.2 pp [9.8, 14.6]: the stronger bot recovers part "
  "of the ground the penalty takes away. On 6×6 Machine God lowers P1's win rate by 11.8 pp [9.7, 13.8], "
  "mostly through more draws (25.1% vs 0.4%), while P1's share of decisive games rises from 73.6% to 82.0%.")
figure(FIG / "fig3_strength.png", "Fig. 4. P1 win rate at the lower and higher bot strength per condition.")
H("F. Robustness: number of random opening moves", 2)
t3 = read("table3_k_sensitivity_formatted")
table(t3, "TABLE V. K-sensitivity (K = 2 − K = 4), paired by seed; exact McNemar, Holm.", cols=[0, 1, 2, 3, 4, 5],
      size=6)
P("For B5-FREE Medium, K = 2 and K = 4 differ by +2.2 pp [−2.8, +7.2] (not significant). For B6-BASE Normal "
  "the difference is +11.6 pp [7.1, 16.1] (Holm p < 0.001): fewer random moves give P1 a larger edge, so "
  "random openings dilute the advantage and the K = 4 figures should be read as lower bounds (Table V).")
P("**Energy.** The tracked part of the simulations (21.1 h) used 1.579 kWh, corresponding to 1.058 kg "
  "CO2e (Table VI).")
t4 = read("table4_energy_formatted")
table(t4, "TABLE VI. Energy and emissions measured by CodeCarbon.", cols=[0, 2, 3, 7], size=6.5)

# ------------------------------------------------------------------ VI discussion
H("VI. Discussion")
P("The game has a strong first-player edge on all three boards, comparable in direction to the solved "
  "k-in-a-row games [1], [2]. The centre penalty is effective where the centre matters most. On 7×7 the "
  "centre opening plus two opponent moves cuts P1's share of decisive games from 80.8% to 57.8% for the Hard "
  "bot, in line with Connect6's logic: an extra stone for the second player offsets the tempo of the first "
  "move [10]. On 5×5 the extra move offsets much less of a centre opening, possibly because a 5-in-a-row or 5-cell shape on a "
  "25-cell board can be built from many cells other than the centre, so the opponent's two stones cannot "
  "cover the threats. This explanation is a hypothesis that the data do not test directly.")
P("Blocking the centre reduces P1's wins on both odd boards, but on 7×7 it does so by creating draws rather "
  "than second-player wins. For a designer this means the block makes 7×7 games more drawish, not more even. "
  "Banning two patterns on 7×7 has no significant effect; the MDE (about 3.6 pp) bounds "
  "how large an effect could have been missed.")
P("Because a first move on the centre is the player's choice, the live penalty only matters if the centre "
  "is attractive. The data support keeping the penalty on 7×7. On 5×5 they support the blocked centre "
  "over the penalty as a balancing tool. Neither rule brings the first player's share of decisive games "
  "near 50% on any board.")

# ------------------------------------------------------------------ VII threats
H("VII. Threats to Validity")
for t in [
    "**Imperfect players.** The bots are depth-limited alpha-beta searchers, not perfect players; results "
    "describe play at their strength only.",
    "**Random openings** (K = 4) dilute the advantage; Table V shows the size of this effect differs by board.",
    "**Double turn not modelled by the bots.** All bots assume strict alternation in their search. In the "
    "forced-centre conditions the double turn falls on moves 2 and 3, which are random or followed by normal "
    "alternation, so the effect is small but not zero.",
    "**Centre block.** The bots were not written for a whole-game block; a wrapper presents the blocked cell "
    "as occupied, which biases both seats equally.",
    "**Breakers** chosen by humans in ranked play (e.g. one-sided bans, the extra-turn token) are not "
    "simulated; only BAN2 is, and with bans applied to both players.",
    "**6×6** has no centre, so the centre rules cannot be tested there.",
    "**Simulated clock.** Search effort per move is fixed by calibration on one machine, which approximates "
    "but does not equal the live time budgets.",
    "**Design change during the run.** The plan was amended after 1,010 games (design v2, Section IV); finished games "
    "were kept, and the removed PEN games were exact copies of FREE games.",
    "**Single implementation.** One engine build on one machine.",
]:
    P("• " + t)

# ------------------------------------------------------------------ VIII conclusion
H("VIII. Conclusion and Future Work")
P("RQ1: the first player wins 64.6–88.5% of decisive games under the live rules. RQ2: the centre penalty "
  "reduces the advantage on 7×7 (−13.4 pp Hard, −6.6 pp Danger) and less on 5×5 (−5.5 pp Medium, not "
  "significant with Hard). "
  "RQ3: blocking the centre lowers P1's win rate by about 19–21 pp on 5×5, and on 7×7 it mainly adds draws. "
  "RQ4: two banned patterns show no significant effect. RQ5: the advantage grows with strength on 5×5 but not "
  "on 7×7 FREE. Next steps: validate against live ranked-match data, add MCTS-based "
  "bots, and tune the size of the penalty.")

# ------------------------------------------------------------------ declarations
H("Declarations")
for d in [
    "**Data and code availability:** simulation code, seeds and raw game records are in the project "
    "repository (branch research/first-player-sim) and will be shared on request [TO CONFIRM: public archive].",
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
