"""Review the two Claude-filled documents, fill the Review 1 templates and the patent Form 1."""
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import openpyxl
from docx import Document
from docx.shared import Inches, Pt
from openpyxl.styles import Alignment

DESK = Path(r"C:/Users/yagya/OneDrive/Desktop")
TPL = Path(__file__).resolve().parent / "docs" / "templates" / "Project Documents"
OUT = Path(__file__).resolve().parent / "docs"
OUT.mkdir(exist_ok=True)
CHANGES = []


# ---------------------------------------------------------------- helpers
def replace_in_doc(doc, old, new, label):
    hit = 0
    paras = list(doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                paras += cell.paragraphs
    for p in paras:
        if old in p.text:
            full = p.text.replace(old, new)
            for r in p.runs[1:]:
                r.text = ""
            if p.runs:
                p.runs[0].text = full
            else:
                p.add_run(full)
            hit += 1
    CHANGES.append(f"{label}: {'changed' if hit else 'NOT FOUND'}: \"{old[:70]}...\" -> \"{new[:90]}...\"")


def H(doc, text, lvl=1):
    try:
        doc.add_heading(text, level=lvl)
    except KeyError:
        r = doc.add_paragraph().add_run(text)
        r.bold = True
        r.font.size = Pt({0: 18, 1: 14, 2: 12}.get(lvl, 11))


def para(doc, text):
    return doc.add_paragraph(text)


def bullets(doc, items):
    for i in items:
        try:
            doc.add_paragraph(i, style="List Bullet")
        except KeyError:
            doc.add_paragraph("• " + i)


def grid(doc, rows):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    try:
        t.style = "Table Grid"
    except Exception:
        pass
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
            for run in t.cell(i, j).paragraphs[0].runs:
                run.font.size = Pt(9)
                run.bold = i == 0
    doc.add_paragraph()


# ---------------------------------------------------------------- 1. handbook + validation form review
hb = Document(DESK / "PentaProtocol_Project_Handbook.docx")
replace_in_doc(hb, "A game is won by completing an active pattern (74 in total), a line (5 on 5×5, 7 on 7×7) or, when the board fills, the largest connected chain of 10 / 15 / 20 stones.",
               "A game is won by completing an active shape pattern (4 / 5 / 6 shapes on 5×5 / 6×6 / 7×7, 60 orientations in total), a line (5 on 5×5, 6 on 6×6, 7 on 7×7) or, when the board fills, a connected chain of 10 / 15 / 20 stones (if both players or neither have one, the game is a draw).",
               "Handbook: win conditions (pattern count and 6×6 line corrected from the server code)")
replace_in_doc(hb, "every bot move must finish within 500 ms",
               "every bot move must finish within its time budget (1.0 s, or 1.5 s for the 7×7 Danger bot)",
               "Handbook: bot move time constraint (500 ms does not match the production bots' budgets)")
replace_in_doc(hb, "Status: initial draft (IEEE format) presented at Review 1; full results at Review 2; target submission 15 April 2027.",
               "Status: full IEEE-format draft prepared from interim simulation data (16,886 of 50,294 games); final numbers after the full run; target submission 15 April 2027.",
               "Handbook: journal status updated")
hb.save(OUT / "PentaProtocol_Project_Handbook_reviewed.docx")

vf = Document(DESK / "PentaProtocol_Major_Project_Validation_Form.docx")
replace_in_doc(vf, "1. Connection games such as Go-Moku have a proven first-player win [1]; the literature proves this but does not test rule changes that reduce the advantage in competitive play.",
               "1. Connection games such as Go-Moku have a proven first-player win [1]. Balancing rules exist (komi, the swap rule, Renju restrictions, Connect6's two-stone turns), but they are rarely measured with large controlled simulations, and no study has tested a centre-specific penalty or how the advantage changes with board size and player strength.",
               "Validation form: research gap 1 (the old claim that no fix was ever tested is false and a reviewer would reject it)")
replace_in_doc(vf, "with every move under 500 ms.", "with every move inside its time budget (≤ 1.5 s).", "Validation form: outcome 3 timing")
replace_in_doc(vf, "every bot move under 500 ms (p95)", "every bot move inside its time budget (≤ 1.5 s, p95)", "Validation form: objective 4 timing")
replace_in_doc(vf, "Wilson CIs, binomial and chi-square tests with Holm correction.",
               "Wilson CIs, binomial tests, paired McNemar tests (chi-square as a secondary check) with Holm correction, and minimum detectable effects at 80% power.",
               "Validation form: methodology 8 (paired tests added, as used in the paper)")
replace_in_doc(vf, "tested with at least 2,500 bot-versus-bot games per rule condition",
               "tested with 2,500 bot-versus-bot games per rule condition and strength (50,294 games planned; 16,886 run so far)",
               "Validation form: bridging point 1 (game counts)")
vf.save(OUT / "PentaProtocol_Major_Project_Validation_Form_reviewed.docx")

# ---------------------------------------------------------------- 2. architecture document
fig, ax = plt.subplots(figsize=(9, 5))
ax.axis("off")
boxes = {
    "Web client\n(Next.js, Vercel)": (0.02, 0.72), "Android app\n(Expo / React Native)": (0.02, 0.42),
    "Cloudflare\n(DNS, TLS, proxy)": (0.27, 0.57),
    "FastAPI server (Railway)\nREST routers + WebSocket rooms\nGameEngine (rules, clocks, breakers)": (0.50, 0.55),
    "Bot service (in-process)\nPython alpha-beta 5×5\nRust engines 6×6 / 7×7 (PyO3)": (0.50, 0.15),
    "MongoDB Atlas\nusers, rooms, matches": (0.80, 0.72), "Redis\nsessions, queues, rate limits": (0.80, 0.42),
    "Payment / Play Billing\n(server-side verification)": (0.80, 0.12),
}
for text, (x, y) in boxes.items():
    ax.add_patch(plt.Rectangle((x, y), 0.19 if x < 0.5 else 0.2, 0.17, fill=False, lw=1.2))
    ax.text(x + 0.095 if x < 0.5 else x + 0.1, y + 0.085, text, ha="center", va="center", fontsize=7.5)
for (x1, y1, x2, y2) in [(0.21, 0.8, 0.27, 0.66), (0.21, 0.5, 0.27, 0.62), (0.46, 0.65, 0.5, 0.64),
                         (0.6, 0.55, 0.6, 0.32), (0.7, 0.68, 0.8, 0.8), (0.7, 0.6, 0.8, 0.5), (0.7, 0.58, 0.8, 0.22)]:
    ax.annotate("", (x2, y2), (x1, y1), arrowprops=dict(arrowstyle="<->", lw=1))
ax.text(0.33, 0.9, "HTTPS (REST) + WSS (moves, 30 s single-use tickets)", fontsize=7.5)
fig.savefig(OUT / "architecture_hld.png", dpi=200, bbox_inches="tight")

ad = Document(TPL / "Architecture Document (3).docx")
H(ad, "PentaProtocol – Architecture Document (Sprint 1)", 1)
H(ad, "1. Chosen architecture: modular monolith with an event-driven real-time layer", 2)
para(ad, "PentaProtocol uses a server-authoritative modular monolith: one FastAPI application, split into "
         "routers (auth, profile, friends, room, game, bot, store, admin, analyze), owns all game rules. Live "
         "play is event-driven: clients send move and breaker events over WebSockets and the server broadcasts "
         "the new state to both players. A monolith was chosen because one team of three runs it on a single "
         "low-cost Railway service, every move must be validated against one consistent game state, and the bot "
         "engines run in the same process for low latency. Microservices would add network hops and deployment "
         "cost without a scaling need at the current user base.")
H(ad, "2. High-level design (HLD)", 2)
ad.add_picture(str(OUT / "architecture_hld.png"), width=Inches(6.3))
bullets(ad, [
    "Clients: Next.js web app (Vercel) and Expo Android app. They render the board and send intents only; they never decide a result.",
    "Edge: Cloudflare for DNS, TLS and proxying.",
    "Application server: FastAPI on Railway. REST for accounts, profile, store and history; WebSocket rooms for matches.",
    "Game engine (app/game/engine.py): move legality, line and pattern wins, full-board chain resolution, the centre rule, breaker state.",
    "Bot service: Python BotEngine for 5×5 and Rust engines (penta_engine, PyO3) for 6×6 and 7×7, with automatic Python fallback.",
    "Data: MongoDB Atlas (users, rooms, match history, ledger) and Redis (sessions, matchmaking queue, rate limits).",
])
H(ad, "3. Low-level design (LLD)", 2)
grid(ad, [["Module", "Responsibility", "Key interfaces"],
          ["routers/auth.py", "Email OTP, Google sign-in, 2FA, JWT cookies", "POST /auth/*; session check in Redis"],
          ["routers/room.py", "Rooms, matchmaking, series flow, breakers, WebSocket move handling", "WS /room/{code}: move, toss_action, ready"],
          ["game/engine.py", "GameEngine.deploy(row, col): validate, place, check wins, centre rule, turn order", "called by room and bot routers"],
          ["core/win_checker*.py, patterns*.py", "Line checks per board, structural pattern variants, full-board resolution", "check_5/6/7_line, check_structural_patterns"],
          ["routers/bot*.py + rust_engine", "Bot move choice per board and difficulty", "POST /bot/move (rate limited)"],
          ["core/anticheat*.py", "Think-time statistics, flags for human review", "admin review queue"],
          ["routers/store.py", "Cosmetics-only store, single currency (ProtoCredits)", "idempotent ledger writes"]])
H(ad, "4. Use cases", 2)
bullets(ad, ["Player: sign up / sign in; play ranked, unranked, bot or friend match; take part in a breaker coin toss; view history and Elo; buy cosmetics.",
             "Admin: review fair-play flags; view match and retention analytics.",
             "System: validate every move; run bot moves; update Elo after a match; record analytics events."])
H(ad, "5. Data flow (move in a ranked game)", 2)
bullets(ad, ["1. Client sends {type: move, row, col} over the authenticated WebSocket.",
             "2. room.py loads the room from MongoDB and rebuilds a GameEngine with the stored board, turn and extra-turn state.",
             "3. GameEngine.deploy validates and applies the move and returns the result (winner, extra turns).",
             "4. The server stores the new state, appends the move log and broadcasts move_made to both players.",
             "5. At game end the series state is updated; at match end Elo, missions and analytics are written."])
H(ad, "6. Sequence (bot game)", 2)
para(ad, "Client → WS move → GameEngine.deploy → (no winner) → bot router → Rust/Python engine search → "
         "GameEngine.deploy(bot move) → broadcast state → client renders.")
H(ad, "7. Deployment", 2)
grid(ad, [["Component", "Platform"], ["API + WebSockets + bots", "Railway (Nixpacks, Python 3.11)"],
          ["Web client", "Vercel"], ["Android app", "Google Play (EAS build)"],
          ["Database", "MongoDB Atlas"], ["Cache / queues", "Redis"], ["DNS / TLS", "Cloudflare"]])
para(ad, "Class, component and sequence diagrams can be drawn from sections 3–6 in draw.io for the slides.")
ad.save(OUT / "Architecture_Document_PentaProtocol.docx")

# ---------------------------------------------------------------- 3. functional document
fd = Document()
H(fd, "PentaProtocol – Functional Document (Sprint 1)", 0)
sections = [
    ("1. Introduction", "PentaProtocol is a real-time competitive strategy game on web and Android, played as a ranked series across 5×5, 6×6 and 7×7 boards. Sprint 1 (11 Nov 2026 – 6 Jan 2027) brings Android to rule parity with the web, adds a guided first match, adds match and retention analytics, and builds the bot simulation harness for the research paper."),
    ("2. Product goal", "Make every match behave the same on every platform, help new players understand how to win before their first ranked game, show the team where players drop out of a series, and measure first-player advantage under the centre rule and breakers."),
    ("3. Demography (users, location)", "Users: strategy and puzzle players aged about 15–35, from casual to ranked; students practising logical reasoning; the operator/admin. Location: India first, worldwide through the web and Google Play."),
]
for h, t in sections:
    H(fd, h, 1)
    para(fd, t)
H(fd, "4. Business processes", 1)
bullets(fd, ["Account creation and sign-in (email OTP, Google, 2FA).",
             "Match making and play: queue → room → series of games → result, Elo update.",
             "Breaker protocols before G3, G6 and G9: coin toss and timed choices.",
             "Onboarding: a new account's first session starts a guided easy bot game.",
             "Analytics: game-number drop-off and D1/D7 retention for the operator.",
             "Research: bot-versus-bot simulation runs on the server rule engine."])
H(fd, "5. Features", 1)
feats = [
    ("Feature #1 – Android rule parity (E3)", "All four breaker flows (Rulebreaker, Timebreaker, Mindbreaker, Limitbreaker), the move log and the pattern viewer work in the Android app as on the web, using the same server messages.",
     "As an Android player, I want every breaker screen and rule the web has, so that matches behave the same on both platforms.",
     ["All four breaker flows usable on Android.", "Move log and pattern viewer available in a match.", "A cross-platform 9-game series shows no rule mismatch.", "Cold start under 3 s on a mid-range phone; no crash in a full series."]),
    ("Feature #2 – Guided onboarding (E4)", "A new player's first session starts a 5×5 training game against the Easy bot, with overlay cards before and after, and tutorial text that matches the live match rule.",
     "As a new player, I want a guided first match and correct rule text, so that I understand how to win before I play ranked.",
     ["Tutorial states the live series rule correctly.", "First session auto-starts an easy 5×5 bot game.", "Tutorial screens load in under 1 s; completion is tracked by E5."]),
    ("Feature #3 – Match and retention analytics (E5)", "The admin dashboard shows how many games each match lasts, the drop-off rate at each game number and at disband, and D1/D7 retention cohorts.",
     "As the operator, I want to see where players drop out of a series, so that I can fix the right part of the game.",
     ["Distribution of games played per match.", "Drop-off rate at each game number and at disband.", "Events written asynchronously, no added gameplay latency, no personal data in exports."]),
    ("Feature #4 – Bot simulation harness (research)", "Runs production bots against each other in-process on the server rule engine with seeded random openings, paired seeds, resumable multiprocessing, CodeCarbon energy logging and statistical analysis.",
     "As the research team, I want reproducible bot-versus-bot games under each rule condition, so that we can measure first-player advantage for the journal paper.",
     ["Same seed gives an identical game.", "The centre-penalty condition grants two opponent moves after a centre first move.", "The blocked centre is never played; banned patterns never win.", "An interrupted run resumes without duplicating or skipping games."]),
]
for h, d, us, ac in feats:
    H(fd, h, 2)
    para(fd, "Description: " + d)
    para(fd, "User story: " + us)
    para(fd, "Acceptance criteria:")
    bullets(fd, ac)
H(fd, "6. Authorization matrix", 1)
grid(fd, [["Function", "Guest", "Player", "Admin"],
          ["Play training / bot game", "Yes", "Yes", "Yes"], ["Ranked / unranked match", "No", "Yes", "Yes"],
          ["Breaker choices in a match", "No", "Yes (own match)", "Yes"], ["Store purchase", "No", "Yes", "Yes"],
          ["Analytics dashboard", "No", "No", "Yes"], ["Fair-play review queue", "No", "No", "Yes"],
          ["Run simulation", "No", "No", "Research team (offline)"]])
H(fd, "7. Assumptions", 1)
bullets(fd, ["Players have a stable connection (about 300 ms round trip or better).",
             "Cloud services stay available on current plans.",
             "The server rule engine is the single source of truth for every platform.",
             "Simulation results describe bot play, not perfect play."])
fd.save(OUT / "Functional_Document_PentaProtocol.docx")

# ---------------------------------------------------------------- 4. functional test cases
wb = openpyxl.load_workbook(TPL / "Functional Test case Template (6).xlsx")
ws = wb.active
for rng in list(ws.merged_cells.ranges):
    if rng.min_row >= 3:
        ws.unmerge_cells(str(rng))
for r in range(3, ws.max_row + 1):
    for c in range(1, 8):
        ws.cell(r, c).value = None
TODO = "To be filled after execution"
cases = [
    ("Android rule parity", "Rulebreaker on Android", "Play to G3 on Android vs web.\nWin the coin toss.\nChoose centre block.", "Both clients show the centre blocked for G3; the server rejects a centre move.", TODO, "Not run", "Repeat with 'force first'."),
    ("Android rule parity", "Timebreaker trap cell", "Reach G6.\nToss winner picks a secret trap cell.\nOpponent plays on it.", "The stone counts as the chooser's; both clients show the same board.", TODO, "Not run", ""),
    ("Android rule parity", "Mindbreaker pattern ban", "Reach G9.\nToss winner bans a pattern.", "The banned pattern no longer wins for the affected player; opponent sees '?' until revealed.", TODO, "Not run", ""),
    ("Android rule parity", "Full 9-game series", "Play a full series web vs Android.", "No rule mismatch; no crash; same final score on both clients.", TODO, "Not run", "Measure cold start (< 3 s)."),
    ("Guided onboarding", "First session auto-start", "Create a new account.\nOpen the app.", "An easy 5×5 bot game starts with intro overlay cards.", TODO, "Not run", ""),
    ("Guided onboarding", "Tutorial rule text", "Open the tutorial.", "Series rule text matches the live server rule.", TODO, "Not run", "Confirm first-to-3 vs first-to-5 with the team."),
    ("Analytics", "Drop-off per game number", "Play and abandon matches at G2 and G5.\nOpen the admin dashboard.", "Drop-off counts appear at G2 and G5; no personal data in export.", TODO, "Not run", ""),
    ("Simulation", "Same seed, same game", "Run pytest test_determinism.", "Two runs with one seed give identical move sequences and results.", TODO, "Not run", "Research test suite"),
    ("Simulation", "Centre penalty", "Run pytest test_centre_penalty / test_forced_centre.", "After a centre first move the opponent plays moves 2 and 3.", TODO, "Not run", ""),
    ("Simulation", "Resume without duplicates", "Run a dry run on a copy of a stopped run, then resume.", "Finished rows unchanged; no duplicate game ids; no errors.", "48 games resumed in 124 s with 12 workers; finished rows byte-identical; no duplicates; no errors.", "Pass", "Dry run on 19 Dec 2026"),
]
wrap = Alignment(wrap_text=True, vertical="top")
for i, row in enumerate(cases, start=3):
    for j, v in enumerate(row, start=1):
        cell = ws.cell(i, j, v)
        cell.alignment = wrap
wb.save(OUT / "Functional_Test_Cases_PentaProtocol.xlsx")

# ---------------------------------------------------------------- 5. sprint retrospective
wb = openpyxl.load_workbook(TPL / "Sprint Retrospective (2) (1).xlsx")
ws = wb.active
rows = [
    ("Simulation harness runs the real server rule engine and production bots in-process; every game is reproducible from its seed.",
     "The pilot showed K = 2 random opening moves could not give 95% unique games at 2,500 games per condition.",
     "Use forced-centre conditions to test the penalty directly.",
     "Switched to K = 4 and added FREE-C / PEN-C conditions (design v2) without discarding finished games."),
    ("Virtual clock made time-budgeted bots deterministic and independent of machine load.",
     "A 5 s real-time move limit flagged games because of CPU load, not the games themselves.",
     "Measure the move limit on the bot's own clock.",
     "Limit moved to the virtual clock with a 60 s real-time guard."),
    ("CodeCarbon energy logging and low-priority runs kept the laptop usable during long runs.",
     "The full run stopped several times (sleep, closed sessions) and is about one third done.",
     "Run unattended on a machine that stays awake, or split runs across team machines.",
     "Keep-awake and resume logic added; finish the remaining ~33,000 games before Review 2."),
    ("[Team to add: product work – Android parity, onboarding, analytics]", "[Team to add]", "[Team to add]", "[Team to add]"),
]
start = 5
for rng in list(ws.merged_cells.ranges):
    if rng.min_row >= start:
        ws.unmerge_cells(str(rng))
for i, row in enumerate(rows):
    for j, v in enumerate(row, start=1):
        c = ws.cell(start + i, j, v)
        c.alignment = wrap
wb.save(OUT / "Sprint1_Retrospective_PentaProtocol.xlsx")

# ---------------------------------------------------------------- 6. patent Form 1
f1 = Document(DESK / "FORM 1_INVENTION DISCLOSURE FORM_PATENT APPLICATION (1) (1).docx")
answers = {
    "Title of invention": "PentaProtocol: a computer-implemented, server-authoritative multi-board pattern-completion game system with a centre-move penalty and pre-game rule-negotiation protocols for reducing first-player advantage.",
    "Describe the invention.": "A software system (game server, clients and AI engines) for a two-player strategy game played as a series across three board sizes (5×5, 6×6, 7×7). A game is won by completing a shape pattern, a line, or a connected chain on a full board. The server validates every move. If the first move is on the centre cell, the opponent receives two consecutive moves. Before set games, a coin toss lets players change the next game's rules (block the centre, force who moves first, cut a clock, place a secret trap cell, ban patterns or take an extra-turn token).",
    "Does the invention provide a new use": "It improves existing k-in-a-row and connection games (tic-tac-toe, Gomoku, Connect6), which are single-board and, in several cases, proven first-player wins (Allis et al., Comput. Intell., 1996, doi:10.1111/j.1467-8640.1996.tb00250.x). It adds a multi-board series, a centre-specific turn penalty and negotiated pre-game rule changes, executed and enforced by a server.",
    "State the Novelty": "Novelty: (1) a centre-move penalty that grants the opponent two consecutive moves only when the opening is on the centre cell; (2) pre-game rule-negotiation protocols decided by coin toss and timed choices, applied by the server to the next game; (3) one match spanning three board sizes with board-specific win sets and chain thresholds. Draft claims: a system comprising a server that stores the game state, validates each move, applies the centre-move penalty and the negotiated rule changes, and determines wins by pattern, line or full-board chain; clients that only send move intents; and board-specific AI engines.",
    "Describe the advantages": "Fairer competitive play (measured reduction of first-player advantage on 7×7); cheating-resistant because the server decides every result; low running cost; quick matches.",
    "Describe how the present invention overcomes": "Existing balancing rules (komi, swap rule, Connect6) apply to one board and are not tied to the centre cell. In simulation of 16,886 bot games (interim), the centre penalty cut the first player's win rate on 7×7 by 13.5 percentage points (95% CI 8.8–18.0).",
    "Describe uses, applications": "Online and mobile competitive gaming, esports formats, educational logic games, and AI benchmarking of balancing rules.",
    "Does the focus of the invention results in societal impact": "Free-to-play logic game that builds strategic reasoning; cosmetics-only store so payment never affects play. Commercial: mobile and web game market, live on pentaprotocol.com and Google Play.",
    "Characterize the disadvantages": "Under Indian Patent Act s.3(m) a method of playing a game, and under s.3(k) a computer program per se, are not patentable; protection would rest on the technical system aspects. The penalty does not significantly reduce the advantage on 5×5 in simulation. Results come from bot play, not perfect play.",
    "Enclose the sketches": "Board layouts with centre cells (paper Fig. 1); architecture diagram (Architecture Document); pattern diagrams from the game client.",
    "Current development status": "Yes. Deployed publicly (web and Android). Tested experimentally with large-scale bot-versus-bot simulation on the server rule engine (seeded random openings, paired seeds, McNemar tests). Data are logged in CSV files with seeds and a run log; energy logged with CodeCarbon. Further development in progress: full simulation run, iOS release, matchmaking.",
    "Please list any of your publications": "Journal manuscript in preparation: \"First-Player Advantage and Balancing Rules in Multi-Board Pattern-Completion Games: A Large-Scale Simulation Study\" (target: Entertainment Computing). Note: publish only after filing if patent rights are to be kept.",
}
filled = set()
for t in f1.tables:
    for row in t.rows:
        cells = row.cells
        for key, val in answers.items():
            if key in cells[0].text or (len(cells) > 1 and key in cells[1].text):
                target = cells[-1]
                if key not in target.text:
                    target.text = val
                else:
                    target.add_paragraph(val)
                filled.add(key)
                break
        if "Title of the invention" in cells[0].text:
            cells[-1].text = answers["Title of invention"]
        if "Major area of invention" in cells[0].text:
            cells[-1].text = "Computer science – game technology and game AI"
        if "Narrow focus area" in cells[0].text:
            cells[-1].text = "Balancing rules for first-player advantage in multi-board pattern-completion games"
        if "Earlier status of research" in cells[0].text:
            cells[-1].text = "Solved-game results (Go-Moku, Connect-Four) and balancing rules (komi, swap rule, Connect6) exist for single-board games."
        if "Novelty?" in cells[0].text:
            cells[-1].text = "Centre-specific two-move penalty, server-enforced pre-game rule negotiation, three-board series."
        if "Possible domain" in cells[0].text:
            cells[-1].text = "Online / mobile competitive games, esports, educational games"
        if "Possible sector" in cells[0].text:
            cells[-1].text = "Gaming and entertainment software"
        if cells[0].text.strip().startswith("Name:"):
            cells[1].text = "Yagya Mishra"
        if "Name of the Authorized Signatory" in cells[0].text:
            cells[-1].text = "Yagya Mishra (individual applicant and assignee)"
        if "Name of the Faculty" in cells[0].text or "Faculty ID" in cells[0].text or "Official E-mail" in cells[0].text:
            cells[-1].text = "Not applicable – individual filing (see note)"
para(f1, "")
para(f1, "Inventor and assignee: Yagya Mishra (sole inventor; rights held individually, no institutional assignment). "
         "Note: this SRM form is for filing through SRM. For a personal filing, the same content goes into the "
         "Indian Patent Office Form 1 (application) and Form 2 (provisional specification). Check s.3(k) and s.3(m) "
         "of the Patents Act with a patent agent before filing, and file before the paper is published.")
f1.save(OUT / "FORM1_Invention_Disclosure_PentaProtocol_filled.docx")
print("Form 1 rows filled:", sorted(filled))
print("\n".join(CHANGES))
