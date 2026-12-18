"""31 Dec corrections to the filled documents (facts taken from backend/). Run once on docs/."""
import copy
from docx import Document
from docx.shared import Inches
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

def boxes_fig(boxes, links, out, size, fs=8):
    fig, ax = plt.subplots(figsize=size); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    for (a, b, label) in links:
        (x1, y1, w1, h1, _), (x2, y2, w2, h2, _) = boxes[a], boxes[b]
        c1, c2 = (x1 + w1 / 2, y1 + h1 / 2), (x2 + w2 / 2, y2 + h2 / 2)
        ax.plot([c1[0], c2[0]], [c1[1], c2[1]], color="#444", lw=1, zorder=1)
        if label: ax.text((c1[0] + c2[0]) / 2, (c1[1] + c2[1]) / 2, label, fontsize=fs - 1, ha="center", va="center",
                          bbox=dict(fc="white", ec="none", pad=1), zorder=2)
    for x, y, w, h, t in boxes.values():
        ax.add_patch(plt.Rectangle((x, y), w, h, fc="#f3f3f3", ec="black", lw=1, zorder=3))
        head, *rest = t.split("\n")
        ax.text(x + w / 2, y + h - 0.022, head, fontsize=fs, weight="bold", ha="center", va="top", zorder=4)
        ax.text(x + w / 2, y + h - 0.07, "\n".join(rest), fontsize=fs - 1, ha="center", va="top", zorder=4)
    fig.savefig(out, dpi=200, bbox_inches="tight"); plt.close(fig)

boxes_fig({
    "web": (0, .70, .19, .16, "Web client\nNext.js, Vercel"), "app": (0, .36, .19, .16, "Android app\nExpo / React Native"),
    "cf": (.25, .53, .15, .16, "Cloudflare\nDNS, TLS, proxy"),
    "api": (.46, .49, .25, .24, "FastAPI server (Railway)\nREST routers\nWebSocket rooms\nGameEngine: rules, breakers"),
    "bot": (.46, .08, .25, .24, "Bot service (in-process)\nPython alpha-beta: 5×5\nRust engines (PyO3):\n6×6 and 7×7"),
    "db": (.78, .74, .22, .22, "MongoDB Atlas\nusers, rooms, queue,\nhistory, payments"),
    "redis": (.78, .42, .22, .22, "Redis\nWebSocket tickets, 2FA and\nreset state, rate limits"),
    "pay": (.78, .08, .22, .22, "Google Play Billing\nplanned, Sprint 2")},
    [("web", "cf", ""), ("app", "cf", ""), ("cf", "api", ""), ("api", "bot", ""), ("api", "db", ""), ("api", "redis", ""), ("api", "pay", "")],
    "docs/architecture_hld.png", (9, 4.6))
boxes_fig({
    "users": (.36, .36, .28, .30, "users\n_id (key)\nusername, email, google_id\nelo, level, placement_matches\nprotocredit_credits"),
    "rooms": (0, .70, .28, .28, "rooms\nroom_code (unique)\nplayer1_id, player2_id\nboard, move_log\nseries points, status"),
    "queue": (0, .36, .28, .24, "matchmaking_queue\nuser_id, room_code\nformat, board_mode, elo\nexpires after 2 h"),
    "hist": (.36, .76, .28, .22, "match_history\nuser_id, opponent_id\nresult, elo_before, elo_after\nplayed_at"),
    "ac": (.72, .72, .28, .22, "anticheat_matches\nper_slot.P1 / P2.user_id\nat (kept 90 days)"),
    "upi": (.72, .38, .28, .22, "upi_payments\nuser_id, utr (unique)\namount, package_id, status"),
    "led": (.72, .03, .28, .22, "protocredit_ledger\nref (unique), user_id\namount, kind, utr"),
    "fr": (.36, .03, .28, .20, "friend_requests\nfrom_user, to_user\nstatus"),
    "dm": (0, .03, .28, .20, "dm_messages\nfrom_user, to_user\ntext, read_at")},
    [("users", "rooms", "2 : N"), ("users", "queue", "1 : N"), ("users", "hist", "1 : N"), ("users", "ac", "2 : N"),
     ("users", "upi", "1 : N"), ("upi", "led", "1 : 1"), ("users", "fr", "2 : N"), ("users", "dm", "2 : N"), ("rooms", "queue", "room_code")],
    "docs/architecture_er.png", (9, 6.4))

f = "docs/Architecture_Document_PentaProtocol.docx"
d = Document(f); P = d.paragraphs
assert "student team can select" in P[1].text
for p in (P[1], P[2]): p._p.getparent().remove(p._p)      # template instruction and its floating outline

def setp(start, new):
    hit = [p for p in d.paragraphs if p.text.startswith(start)]; assert len(hit) == 1, (start, len(hit))
    hit[0].runs[0].text = new
    for r in hit[0].runs[1:]: r.text = ""
def setc(old, new):
    hit = [p for t in d.tables for r in t.rows for c in r.cells for p in c.paragraphs if p.text == old]; assert hit, old
    for p in hit: p.runs[0].text = new
setp("• Clients:", "• Clients: Next.js web app (Vercel) and Expo Android app. In online matches they draw the board and send intents only; the server decides every result. Practice games against bots run in the client, which asks the server for each bot move.")
setp("• Data:", "• Data: MongoDB Atlas (users with the current session, rooms, matchmaking queue, match history, payments and ledger) and Redis (WebSocket tickets, 2FA and password-reset state, rate limits).")
setp("Client → WS move", "Client places the player's stone and checks for a win → POST /api/bot/move with the board, active patterns and difficulty → bot router (at most 60 requests a minute per user) → Python engine (5×5) or Rust engine (6×6, 7×7, with Python fallback) → chosen cell returned → client places the bot's stone and checks for a win.")
setc("POST /auth/*; session check in Redis", "POST /api/auth/*; session id checked in MongoDB")
setc("POST /bot/move (rate limited)", "POST /api/bot/move (rate limited)")
setc("WS /room/{code}: move, toss_action, ready", "WS /api/room/ws/{room_code}/{player_slot}: move, toss_action, ready")
setc("Cache / queues", "Tickets / rate limits")

pic = [p for p in d.paragraphs if p._p.xpath(".//w:drawing")][0]
pic.runs[0]._r.getparent().remove(pic.runs[0]._r); pic.add_run().add_picture("docs/architecture_hld.png", width=Inches(6.3))

last = d.paragraphs[-1]; assert last.text.startswith("Class, component")
head = [p for p in d.paragraphs if p.text == "7. Deployment"][0]
bul = [p for p in d.paragraphs if p.text.startswith("• Edge")][0]
tab = d.tables[0]
def add(src, text):
    q = copy.deepcopy(src._p); last._p.addprevious(q)
    from docx.text.paragraph import Paragraph
    q = Paragraph(q, src._parent)
    for r in q.runs[1:]: r._r.getparent().remove(r._r)
    q.runs[0].text = text; return q
def addtable(rows):
    from docx.table import Table
    t = copy.deepcopy(tab._tbl); last._p.addprevious(t); t = Table(t, tab._parent)
    while len(t.rows) > len(rows): t._tbl.remove(t.rows[-1]._tr)
    while len(t.rows) < len(rows): t._tbl.append(copy.deepcopy(t.rows[-1]._tr))
    for r, vals in zip(t.rows, rows):
        for c, v in zip(r.cells, vals):
            p = c.paragraphs[0]; p.runs[0].text = v
            for x in p.runs[1:]: x.text = ""
add(head, "8. Database"); add(head, "8.1 ER diagram")
p = add(bul, ""); p.add_run().add_picture("docs/architecture_er.png", width=Inches(6.0))
add(head, "8.2 Schema design")
add(bul, "MongoDB stores documents, so the relations above are id fields that the server resolves; the database does not enforce foreign keys. Main collections and indexes:")
addtable([["Collection", "Purpose", "Index / rule"],
    ["users", "Account, rating, balance, cosmetics", "username unique; google_id unique; email unique for non-Google accounts"],
    ["rooms", "Live match: board, turn, series points, move log", "room_code unique; status + format + created_at"],
    ["matchmaking_queue", "Players waiting for an opponent", "created_at, removed after 2 hours"],
    ["match_history", "One finished match per player", "user_id + played_at"],
    ["upi_payments, protocredit_ledger", "Payment requests and credited amounts", "utr unique; ref unique, so nothing is credited twice"],
    ["anticheat_matches", "Think-time summary per match", "kept 90 days"]])
add(head, "9. Data exchange contract"); add(head, "9.1 Frequency of data exchanges")
add(bul, "• Online match: one message per move or breaker choice, broadcast at once to both players.")
add(bul, "• Bot game: one request per bot move. Profile, history, store: on request.")
add(bul, "• Connecting to a match: one single-use ticket, valid for 30 seconds.")
add(head, "9.2 Data sets")
addtable([["Message", "Direction", "Main fields"],
    ["move", "client → server", "type, row (0–6), col (0–6), think_ms"],
    ["move_made", "server → both clients", "board, winner, win_line, game_status, extra_turns, series points"],
    ["toss_action", "client → server", "breaker coin-toss choices"],
    ["POST /api/bot/move", "client → server", "board, current_player, difficulty, selected_patterns, moves_played"],
    ["match_history row", "server → MongoDB", "user_id, opponent_id, result, elo_before, elo_after, played_at"]])
add(head, "9.3 Mode of exchanges")
add(bul, "• API: JSON over HTTPS (REST) for accounts, profile, store and bot moves; JSON over secure WebSocket for matches.")
add(bul, "• Queue: the matchmaking_queue collection in MongoDB; there is no separate message broker.")
add(bul, "• File: the research simulation writes CSV files; the live game exchanges no files.")
last._p.getparent().remove(last._p)
d.save(f)

def swap(f, pairs):
    d = Document(f); n = 0
    def paras(o):
        yield from o.paragraphs
        for t in o.tables:
            for r in t.rows:
                for c in r.cells: yield from paras(c)
    for old, new in pairs:
        k = 0
        for p in paras(d):
            for r in p.runs:
                if old in r.text: r.text = r.text.replace(old, new); k += 1
        assert k, (f, old)
    d.save(f)
swap("docs/FORM1_Invention_Disclosure_PentaProtocol_filled.docx", [("Further development in progress: full simulation run, iOS release, matchmaking.", "The simulation runs are complete (71,046 games). Further development in progress: iOS release, matchmaking.")])
swap("docs/PentaProtocol_Major_Project_Validation_Form_reviewed.docx", [("Redis holds sessions, queues and rate limits.", "Redis holds tickets, 2FA state and rate limits.")])
