"""Design v3: chosen penalty moves, a census of penalty moves, and the live Mindbreaker (7x7 game 9).

CB  (bot-chosen reply). Move 1 is the centre. P2's whole reply turn is chosen by P2's bot: one stone in
    *-FREE-CB, two in *-PEN-CB. Then K random moves (same cells, same owners in both arms), then the bots.
    P1 is to move in both arms, so the arms differ by exactly one chosen P2 stone.
ALL (census). Move 1 is the centre, then EVERY possible reply: all single cells (*-FREE-ALL) or all
    unordered pairs (*-PEN-ALL), under every 5x5 pattern set. No random moves: the bots play the rest.
MB  (Mindbreaker, toss winner bans). Two seeded random shapes stop counting for the token holder only.
    The holder is not told which. The holder has one token: two stones in one turn. Centre rule off.
    H1/H2: holder plays first/second. E: token on the holder's first turn (both stones bot-chosen, the K
    random moves are the other opening moves). S: K random moves first, then the token is saved (below).

The production bots know one pattern set for both players, strict alternation and no token, so a small
rule layer sits around them in MB games:
  1. complete an own win that is one stone away;
  2. holder, token unused (S): use it if two stones win, or if the banner has two or more separate
     winning cells and two stones stop them all, or if 8 or fewer cells are empty;
  3. block an opponent win that is one stone away;
  4. banner, while the token is unused: if the holder could win with two stones after the bot's move,
     play the cell that leaves the fewest such wins instead (the bot's move if it is as good);
  5. otherwise the bot's own move.
Holder: believes every shape counts until it completes one that does not win; then it drops that shape.
Banner: searches with all six shapes, or, once the holder has 5+ stones in an open banned shape, with the
holder's set, so it does not defend against shapes that cannot win.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

from . import bots as botmod
from .conditions import CONDITIONS, centre_cell, draw_patterns, opening_perms, stream

LINES = ("LINE", "DIAGONAL")
SPECIALS5 = 4  # pattern sets on 5x5: one of four shapes left out
LATE_EMPTY = 8


@dataclass(frozen=True)
class V3:
    kind: str  # CB, ALL, MB
    holder: str = ""
    early: bool = False


SPEC = {
    "B5-FREE-CB": V3("CB"), "B5-PEN-CB": V3("CB"), "B7-FREE-CB": V3("CB"), "B7-PEN-CB": V3("CB"),
    "B5-FREE-ALL": V3("ALL"), "B5-PEN-ALL": V3("ALL"), "B7-FREE-ALL": V3("ALL"), "B7-PEN-ALL": V3("ALL"),
    "B7-MB-H1E": V3("MB", "P1", True), "B7-MB-H1S": V3("MB", "P1"),
    "B7-MB-H2E": V3("MB", "P2", True), "B7-MB-H2S": V3("MB", "P2"),
}


@lru_cache(None)
def replies(n: int, stones: int):
    c = centre_cell(n)
    cells = [(r, k) for r in range(n) for k in range(n) if (r, k) != c]
    return list(combinations(cells, stones))


def census_size(cid: str):
    """Number of games in a census condition, None for the others."""
    if SPEC.get(cid, V3("")).kind != "ALL":
        return None
    cond = CONDITIONS[cid]
    return len(replies(cond.board, 2 if cond.penalty else 1)) * (SPECIALS5 if cond.board == 5 else 1)


def other(p):
    return "P2" if p == "P1" else "P1"


_PL: dict = {}


def placements(prod):
    """7x7: shape name -> list of 7-cell placements (LINE and DIAGONAL included)."""
    if not _PL:
        p7, n = prod.patterns7, 7
        for name, base in p7.BASE_PATTERNS_7.items():
            out = set()
            for var in p7.generate_variants_7(base):
                r0, c0 = min(r for r, _ in var), min(c for _, c in var)
                var = [(r - r0, c - c0) for r, c in var]
                for dr in range(n - max(r for r, _ in var)):
                    for dc in range(n - max(c for _, c in var)):
                        out.add(frozenset((r + dr, c + dc) for r, c in var))
            _PL[name] = sorted(out, key=sorted)
        _PL["LINE"] = [frozenset((i, j) for j in range(n)) for i in range(n)] + \
                      [frozenset((j, i) for j in range(n)) for i in range(n)]
        _PL["DIAGONAL"] = [frozenset((i, i) for i in range(n)), frozenset((i, n - 1 - i) for i in range(n))]
    return _PL


def gaps(prod, board, me, names, most):
    """Sets of empty cells (at most ``most``) that complete a placement for ``me``."""
    out = set()
    for name in names:
        for pl in placements(prod)[name]:
            miss = []
            for r, c in pl:
                v = board[r][c]
                if v is None:
                    miss.append((r, c))
                    if len(miss) > most:
                        break
                elif v != me:
                    break
            else:
                if miss:
                    out.add(frozenset(miss))
    return out


class Seat:
    """One Mindbreaker player: the production bot plus the rule layer in the module docstring."""

    def __init__(self, prod, key, calibration, scale, me, names, legal_holder, is_holder, token, late_ok):
        self.prod, self.me, self.opp, self.names = prod, me, other(me), list(names)
        self.make = lambda s: botmod.make_bot(prod, key, s, calibration, scale)
        self.is_holder, self.legal_holder = is_holder, list(legal_holder)
        self.believed = list(names)  # own shapes this player thinks count
        self.full = self.make(self.names)
        self.reduced = None if is_holder else self.make(self.legal_holder)
        self.vdt = 0.0
        self.tactical = 0

    def engine_move(self, board, moves_played):
        bot = self.full
        if not self.is_holder:
            banned = [x for x in self.names if x not in self.legal_holder]
            for name in banned:
                for pl in placements(self.prod)[name]:
                    vals = [board[r][c] for r, c in pl]
                    if self.me not in vals and vals.count(self.opp) >= 5:
                        bot = self.reduced
        mv = tuple(bot.choose(board, self.me, moves_played, None))
        self.vdt = bot.last_virtual_s or 0.0
        return mv

    def learn(self, board, cell):
        """Holder: a shape completed through ``cell`` did not win, so it must be banned."""
        lost = [n for n in self.believed if n not in LINES and any(
            cell in pl and all(board[r][c] == self.me for r, c in pl) for pl in placements(self.prod)[n])]
        if lost:
            self.believed = [n for n in self.believed if n not in lost]
            self.full = self.make(self.believed)
        return lost

    def turn(self, board, moves_played, token_live, may_use):
        """Returns (stones to place, token reason or '')."""
        self.vdt = 0.0
        opp_names = self.names if self.is_holder else self.legal_holder
        own1 = gaps(self.prod, board, self.me, self.believed, 1)
        if own1:
            return [min(next(iter(g)) for g in own1)], ""
        opp1 = sorted({next(iter(g)) for g in gaps(self.prod, board, self.opp, opp_names, 1)})
        empties = sum(v is None for row in board for v in row)
        if self.is_holder and may_use and empties >= 2:
            own2 = gaps(self.prod, board, self.me, self.believed, 2)
            if own2:
                return sorted(min(own2, key=sorted)), "win"
            if len(opp1) == 2:
                return opp1, "defend"
            if empties <= LATE_EMPTY and not opp1:
                return [self.engine_move(board, moves_played)], "late"
        if opp1:
            self.tactical += 1
            return [opp1[0]], ""
        mv = self.engine_move(board, moves_played)
        if not self.is_holder and token_live:
            threats = gaps(self.prod, board, self.opp, opp_names, 2)
            if threats and any(mv not in g for g in threats):
                cells = sorted({c for g in threats for c in g})
                best = max(cells, key=lambda c: (sum(c in g for g in threats), c == mv, (-c[0], -c[1])))
                if sum(best in g for g in threats) > sum(mv in g for g in threats):
                    self.tactical += 1
                    mv = best
        return [mv], ""


def play_v3(prod, task, calibration, random_bot=False):
    from . import game as G

    cond, spec, n = CONDITIONS[task.condition_id], SPEC[task.condition_id], CONDITIONS[task.condition_id].board
    t0 = time.perf_counter()
    active, banned = draw_patterns(prod, cond, task.seed)
    centre = centre_cell(n)
    fixed, k = [], task.k
    if spec.kind == "ALL":
        k = 0
        table = replies(n, 2 if cond.penalty else 1)
        if n == 5:
            out = prod.patterns5.SPECIAL_PATTERN_NAMES_5[task.game_id // len(table)]
            active = [p for p in prod.patterns5.PATTERN_NAMES_5 if p != out]
        fixed = list(table[task.game_id % len(table)])
    legal = {"P1": active, "P2": active}
    if spec.kind == "MB":
        specials = [p for p in active if p not in LINES]
        pick = stream(task.seed, "ban").sample(specials, 2)  # the same draw as B7-BAN2
        banned = [p for p in active if p in pick]
        legal[spec.holder] = [p for p in active if p not in banned]
        eng = prod.engine_mod.GameEngine(board_mode="7x7", selected_pattern_ids=list(active),
                                         selected_pattern_ids_p1=legal["P1"], selected_pattern_ids_p2=legal["P2"])
        eng.suppress_center_opening = True
    else:
        eng = G.build_engine(prod, cond, active)
    key = task.bot_key or botmod.bot_key(n, task.strength, prod.rust is not None)
    if spec.kind == "MB":
        seats = {p: Seat(prod, key, calibration, task.budget_scale, p, active, legal[spec.holder],
                         p == spec.holder, True, True) for p in ("P1", "P2")}
        engine_used = seats["P1"].full.engine_used
    else:
        seats = {p: botmod.make_bot(prod, key, active, calibration, task.budget_scale) for p in ("P1", "P2")}
        engine_used = seats["P1"].engine_used
    perms = opening_perms(task.seed, n, k) if k else []

    moves, movers, src = [], [], []  # src: F forced, C census, R random, B bot
    queue, used, token_ply, token_why, learned = [], 0, -1, "", []
    status, error, full_board, double = None, "", False, False
    mreal = mvirt = 0.0
    while eng.winner is None:
        ply, player = len(moves), eng.current_player
        if ply >= n * n + 5:
            status = "aborted"
            break
        holder_first_turn = (spec.kind == "MB" and spec.early and player == spec.holder
                             and (token_ply < 0 or (token_ply == ply - 1 and eng.extra_turns == 1)))
        chosen_reply = spec.kind == "CB" and player == "P2" and "1" not in movers[1:] and ply >= 1 and \
            (ply == 1 or (cond.penalty and ply == 2))
        start = time.perf_counter()
        vdt = 0.0
        if spec.kind != "MB" and ply == 0:
            mv, s = centre, "F"
        elif spec.kind == "ALL" and ply <= len(fixed):
            mv, s = fixed[ply - 1], "C"
        elif queue:
            mv, s = queue.pop(0), "B"
        elif used < k and not chosen_reply and not holder_first_turn:
            mv, s = next(divmod(i, n) for i in perms[used] if eng.board[i // n][i % n] is None), "R"
            used += 1
        elif spec.kind == "MB":
            s, seat = "B", seats[player]
            if holder_first_turn:
                if token_ply < 0:
                    eng.extra_turns, token_ply, token_why = 2, ply, "opening"
                mv, vdt = seat.engine_move(eng.board, eng.moves_played), seat.vdt
            else:
                live = token_ply < 0
                stones, why = seat.turn(eng.board, eng.moves_played, live,
                                        live and player == spec.holder and eng.extra_turns == 0)
                if why:  # what the live server does for rb_use_extra_turn
                    eng.extra_turns, token_ply, token_why = 2, ply, why
                mv, queue, vdt = stones[0], stones[1:], seat.vdt
        else:
            s, seat = "B", seats[player]
            mv = tuple(seat.choose(eng.board, player, eng.moves_played, None))
            vdt = seat.last_virtual_s or 0.0
        dt = time.perf_counter() - start
        mreal, mvirt = max(mreal, dt * 1000), max(mvirt, vdt * 1000)
        if vdt > task.move_time_limit_s:
            status, error = "bot_timeout", f"{vdt:.2f} s on the bot's clock at ply {ply}"
            break
        if dt > task.real_guard_s:
            status, error = "error", f"real-time guard: {dt:.1f} s at ply {ply}"
            break
        res = eng.deploy(*mv)
        if not res.get("success"):
            status, error = "error", f"engine rejected {mv} at ply {ply}"
            break
        moves.append(tuple(mv))
        movers.append("1" if player == "P1" else "2")
        src.append(s)
        double = double or (ply == 0 and res.get("extra_turns") == 2)
        full_board = full_board or res.get("connectionScores") is not None
        if spec.kind == "MB" and player == spec.holder and eng.winner is None:
            lost = seats[player].learn(eng.board, tuple(mv))
            learned += lost
            if lost:
                queue = []
    result = {"P1": "P1_win", "P2": "P2_win", "DRAW": "draw"}.get(eng.winner) if status is None else status
    win_type, pid = "none", ""
    if status is None and eng.winner in ("P1", "P2"):
        win_type, pid = G.classify_win(prod, cond, eng, moves[-1], eng.winner, legal[eng.winner], full_board)
    return {
        "game_id": task.game_id, "condition_id": cond.cid, "board": f"{n}x{n}", "strength": task.strength,
        "bot_p1": key, "bot_p2": key, "engine_used": engine_used, "seed": task.seed, "random_opening_k": k,
        "active_patterns": "|".join(active), "banned_patterns": "|".join(banned), "first_player": "P1",
        "result": result, "win_type": win_type, "winning_pattern_id": pid, "num_moves": len(moves),
        "centre_played_first_move": str(bool(moves) and moves[0] == centre).lower(),
        "double_turn_triggered": str(double).lower(),
        "move_sequence": " ".join(G.cell_name(r, c) for r, c in moves),
        "duration_ms": round((time.perf_counter() - t0) * 1000, 1), "x_movers": " ".join(movers),
        "x_opening_redraws": 0, "x_max_move_ms": round(mreal, 1), "x_max_move_virtual_ms": round(mvirt, 1),
        "x_bot_key": key, "x_error": error, "x_src": "".join(src), "x_holder": spec.holder,
        "x_token_ply": token_ply, "x_token_why": token_why, "x_ban_learned": "|".join(learned),
        "x_tactical": sum(getattr(s, "tactical", 0) for s in seats.values()),
    }
