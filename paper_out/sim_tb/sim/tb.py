"""Design v4: the live Timebreaker (6x6, game 6), read from GameScreen.tsx and engine.py on 31 Dec 2026.

Live rule. One player (the HOLDER) gets a secret trap cell AND a 1:00 clock instead of 8:00; the other
player decides who moves first (toss winner takes the cell -> loser picks the first player; toss winner picks
the first player -> loser gets the cell and the short clock). A stone placed on the trap cell by either player
counts as the holder's. The cell is hidden from the opponent until it is played.

Conditions (1 / 2 = the holder moves first / second)
  B6-TB-NONE       no trap, normal clocks (paired control)
  B6-TB-T1, -T2    trap only
  B6-TB-C1, -C2    short clock only
  B6-TB-L1, -L2    both: the live rule
  B6-TB-U1, -U2    trap only, but the holder's bot ignores its own trap (check of the holder rule)
  B6-TB-ALL1,-ALL2 census: the live rule with every one of the 36 cells, REPS openings each

Clock. The bots use at most 1 s a move and place at most 18 stones, so 1:00 never runs out for them. The cut is
therefore modelled as thinking time in proportion: 60 s / 480 s = 1/8 of the bot's search budget.
Openings. K random moves as in the main run, except that they skip the trap cell (in every arm, so arms stay
paired): the trap is only ever sprung by a move that a bot chose.
Knowledge. The opponent's bot is not told where the trap is and plays normally. The holder's bot sees the unplayed
trap cell as its own stone: the opponent can never use that cell and cannot block it. Because the stone is not
there yet, three rules come first: complete a real win; block a real win of the opponent; if only the trap
cell is left, play it.
Cell. The holder's cell is chosen from the census (choose_cell.py), then tested on other seeds.
"""
from __future__ import annotations

import json
import time

from . import bots as botmod
from .conditions import CONDITIONS, Condition, draw_patterns, game_seed, opening_perms
from .paths import RESEARCH_DIR

N, REPS, CLOCK_SCALE = 6, 25, 60 / 480
CENSUS_SEED0 = 1_000_000  # census openings come from seeds the tests never use
CHOSEN = RESEARCH_DIR / "results" / "chosen_cell.json"
SPEC = {"B6-TB-NONE": ("", False, False, True)}  # holder, trap, clock, aware
for i, h in ((1, "P1"), (2, "P2")):
    SPEC.update({f"B6-TB-T{i}": (h, True, False, True), f"B6-TB-C{i}": (h, False, True, True),
                 f"B6-TB-L{i}": (h, True, True, True), f"B6-TB-U{i}": (h, True, False, False),
                 f"B6-TB-ALL{i}": (h, True, True, True)})
for c in SPEC:
    CONDITIONS[c] = Condition(c, 6, False, False, 0, "6x6 Timebreaker")
_PL: list = []


def census_size(cid):
    return N * N * REPS if "ALL" in cid else None


def placements(prod):
    if not _PL:
        out = set()
        for base in prod.patterns6.BASE_PATTERNS_6.values():
            for var in prod.patterns6.generate_variants_6(base):
                r0, c0 = min(r for r, _ in var), min(c for _, c in var)
                for dr in range(N):
                    for dc in range(N):
                        q = frozenset((r - r0 + dr, c - c0 + dc) for r, c in var)
                        if all(r < N and c < N for r, c in q):
                            out.add(q)
        out |= {frozenset((i, j) for j in range(N)) for i in range(N)} | {frozenset((j, i) for j in range(N)) for i in range(N)}
        out |= {frozenset((i, i) for i in range(N)), frozenset((i, N - 1 - i) for i in range(N))}
        _PL.extend(sorted(out, key=sorted))
    return _PL


def one_away(prod, board, me):
    """Empty cells that complete a line or shape for ``me``."""
    out = set()
    for q in placements(prod):
        miss = [x for x in q if board[x[0]][x[1]] != me]
        if len(miss) == 1 and board[miss[0][0]][miss[0][1]] is None:
            out.add(miss[0])
    return sorted(out)


def play_tb(prod, task, calibration):
    from . import game as G
    cond = CONDITIONS[task.condition_id]
    holder, trap_on, clock_on, aware = SPEC[task.condition_id]
    t0 = time.perf_counter()
    active, _ = draw_patterns(prod, cond, task.seed)
    seed = task.seed
    if "ALL" in task.condition_id:
        cell, seed = divmod(task.game_id % 36, N), game_seed(6, CENSUS_SEED0 + task.game_id // 36)
    else:
        cell = tuple(json.loads(CHOSEN.read_text())[task.strength])
    eng = prod.engine_mod.GameEngine(board_mode="6x6", selected_pattern_ids=list(active),
                                     rb6_special_cell={"r": cell[0], "c": cell[1], "owner": holder} if trap_on else None)
    key = task.bot_key or botmod.bot_key(6, task.strength, prod.rust is not None)
    seats = {p: botmod.make_bot(prod, key, active, calibration, CLOCK_SCALE if clock_on and p == holder else 1.0)
             for p in ("P1", "P2")}
    perms = opening_perms(seed, N, task.k)
    moves, movers, src, used = [], [], [], {"P1": 0.0, "P2": 0.0}
    status, error, full_board, trap_ply, trap_by, rule = None, "", False, -1, "", 0
    mreal = mvirt = 0.0
    while eng.winner is None:
        ply, p = len(moves), eng.current_player
        start, vdt, s = time.perf_counter(), 0.0, "B"
        if ply < task.k:
            mv = next(divmod(i, N) for i in perms[ply] if eng.board[i // N][i % N] is None and divmod(i, N) != cell)
            s = "R"
        else:
            view, forced = eng.board, None
            if trap_on and aware and p == holder and trap_ply < 0:
                other = "P2" if p == "P1" else "P1"
                own = one_away(prod, eng.board, p)
                opp = [x for x in one_away(prod, eng.board, other) if x != cell]
                forced = own[0] if own else opp[0] if opp else cell if eng.moves_played == N * N - 1 else None
                view = [list(r) for r in eng.board]
                view[cell[0]][cell[1]] = p
            if forced:
                mv, s = forced, "T"
                rule += 1
            else:
                mv = tuple(seats[p].choose(view, p, eng.moves_played, None))
                vdt = seats[p].last_virtual_s or 0.0
                used[p] += vdt * seats[p].budget_scale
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
        moves.append(tuple(mv)); movers.append(p[1]); src.append(s)
        if trap_on and tuple(mv) == cell:
            trap_ply, trap_by = ply, "holder" if p == holder else "opponent"
        full_board = full_board or res.get("connectionScores") is not None
    result = {"P1": "P1_win", "P2": "P2_win", "DRAW": "draw"}.get(eng.winner) if status is None else status
    win_type, pid = "none", ""
    if status is None and eng.winner in ("P1", "P2"):
        win_type, pid = G.classify_win(prod, cond, eng, moves[-1], eng.winner, active, full_board)
    return {
        "game_id": task.game_id, "condition_id": cond.cid, "board": "6x6", "strength": task.strength, "bot_p1": key,
        "bot_p2": key, "engine_used": seats["P1"].engine_used, "seed": seed, "random_opening_k": task.k,
        "active_patterns": "|".join(active), "banned_patterns": "", "first_player": "P1", "result": result,
        "win_type": win_type, "winning_pattern_id": pid, "num_moves": len(moves), "centre_played_first_move": "false",
        "double_turn_triggered": "false", "move_sequence": " ".join(G.cell_name(*m) for m in moves),
        "duration_ms": round((time.perf_counter() - t0) * 1000, 1), "x_movers": " ".join(movers), "x_opening_redraws": 0,
        "x_max_move_ms": round(mreal, 1), "x_max_move_virtual_ms": round(mvirt, 1), "x_bot_key": key, "x_error": error,
        "x_src": "".join(src), "x_holder": holder, "x_trap": G.cell_name(*cell), "x_trap_ply": trap_ply,
        "x_trap_by": trap_by, "x_rule_moves": rule, "x_clock_p1_s": round(used["P1"], 3), "x_clock_p2_s": round(used["P2"], 3),
    }
