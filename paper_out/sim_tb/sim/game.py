"""One bot-vs-bot game on the real server rule engine.

Rules come from ``app.game.engine.GameEngine`` (move legality, line / pattern
wins, full-board chain resolution, centre rule). The research layer only adds:

* the FREE condition: ``suppress_center_opening = True`` (an existing engine
  flag, used live for the 7x7 Mindbreaker game);
* the BLOCK condition: the centre is removed from the legal moves. If every
  other cell fills, the game is resolved with the server's own full-board
  function (``resolve_full_board*``), because the engine only resolves a full
  board at exactly N*N stones;
* BAN2: the engine is built with the banned patterns removed from the active
  set for both players;
* forced centre (the -C conditions, design v2): move 1 is always the centre
  (C3 / D4); the K random opening moves follow as moves 2..K+1, drawn from the
  same seeded cell orders as in the other conditions; then the bots play;
* safety limits: max moves = cells + 5 (``aborted``) and a 5 s per-move time
  limit (``bot_timeout``). The bots run on a virtual clock (vclock.py), so the
  5 s is measured on that clock: deterministic, independent of CPU load. A bot
  on its production budget (1.0 / 1.5 s) cannot reach it, so it only catches a
  bot that ignores its budget. A separate real-time guard (60 s, checked when the
  move returns) records a move that is pathologically slow in real time as
  ``error``. Real seconds per move are still logged (``x_max_move_ms``).
  The pilot runs (results/pilot/run_20261218T16*) used a 5 s real-time limit.
"""

from __future__ import annotations


import time
from dataclasses import asdict, dataclass, field

from . import bots as botmod
from .conditions import BOARD_MODE, CONDITIONS, centre_cell, draw_patterns, opening_perms, stream

CSV_FIELDS = [
    "game_id", "condition_id", "board", "strength", "bot_p1", "bot_p2", "engine_used",
    "seed", "random_opening_k", "active_patterns", "banned_patterns",
    "first_player", "result", "win_type", "winning_pattern_id", "num_moves",
    "centre_played_first_move", "double_turn_triggered", "move_sequence", "duration_ms",
]
# Extra audit columns, after the spec's columns.
CSV_EXTRA = ["x_movers", "x_opening_redraws", "x_max_move_ms", "x_max_move_virtual_ms", "x_bot_key", "x_error",
             "x_src", "x_holder", "x_trap", "x_trap_ply", "x_trap_by", "x_rule_moves", "x_clock_p1_s", "x_clock_p2_s"]
ALL_FIELDS = CSV_FIELDS + CSV_EXTRA

MOVE_TIME_LIMIT_S = 5.0  # spec's per-move limit, on the bot's (virtual) clock
REAL_GUARD_S = 60.0  # real-time guard; exceeding it records the game as an error


@dataclass
class GameTask:
    game_id: int
    condition_id: str
    strength: str
    seed: int
    k: int = 2
    bot_key: str = ""  # "" -> chosen from board/strength/rust availability; "random" for tests
    budget_scale: float = 1.0
    move_time_limit_s: float = MOVE_TIME_LIMIT_S
    real_guard_s: float = REAL_GUARD_S
    out_file: str = field(default="", compare=False)


def cell_name(r: int, c: int) -> str:
    return f"{chr(65 + c)}{r + 1}"  # same notation as the game log: column letter, row number


def build_engine(prod, cond, active):
    eng = prod.engine_mod.GameEngine(board_mode=BOARD_MODE[cond.board], selected_pattern_ids=list(active))
    # FREE / BLOCK: no centre penalty. 6x6 has no centre rule in the engine anyway.
    eng.suppress_center_opening = not cond.penalty
    return eng


def _line_fn(prod, board):
    return {5: prod.win5.check_5_line, 6: prod.win6.check_6_line, 7: prod.win7.check_7_line}[board]


def _full_board_fn(prod, board):
    return {5: prod.win5.resolve_full_board, 6: prod.win6.resolve_full_board_6,
            7: prod.win7.resolve_full_board_7}[board]


def _shape_tables(prod, board):
    if board == 5:
        return prod.patterns5.BASE_PATTERNS_5, prod.patterns5.generate_variants
    if board == 6:
        return prod.patterns6.BASE_PATTERNS_6, prod.patterns6.generate_variants_6
    return prod.patterns7.BASE_PATTERNS_7, prod.patterns7.generate_variants_7


def identify_shape(prod, board, coords, active):
    """Name of the active structural pattern whose placement is exactly ``coords``."""
    target = {tuple(x) for x in coords}
    base, gen = _shape_tables(prod, board)
    for name in active:
        if name not in base:
            continue
        for var in gen(base[name]):
            max_r = max(r for r, _ in var)
            max_c = max(c for _, c in var)
            for br in range(board - max_r):
                for bc in range(board - max_c):
                    if {(br + r, bc + c) for r, c in var} == target:
                        return name
    return "UNKNOWN"


def classify_win(prod, cond, eng, last, owner, active, full_board):
    """(win_type, winning_pattern_id) using the server's own check functions."""
    if eng.winner not in ("P1", "P2"):
        return "none", ""
    if full_board:
        return "chain", "CHAIN"
    r, c = last
    player_patterns = active
    win, line = _line_fn(prod, cond.board)(eng.board, r, c, owner, eng.DIRECTIONS, cond.board,
                                           selected_patterns=player_patterns)
    if win:
        rows = {x for x, _ in line}
        cols = {y for _, y in line}
        return "line", ("LINE" if len(rows) == 1 or len(cols) == 1 else "DIAGONAL")
    return "pattern", identify_shape(prod, cond.board, eng.winner_line, active)


def play_game(prod, task: GameTask, calibration: dict | None, random_bot: bool = False) -> dict:
    from .tb import SPEC as TB, play_tb
    if task.condition_id in TB:
        return play_tb(prod, task, calibration)
    from .v3 import SPEC, play_v3
    if task.condition_id in SPEC:
        return play_v3(prod, task, calibration, random_bot)
    cond = CONDITIONS[task.condition_id]
    n = cond.board
    t_start = time.perf_counter()
    active, banned = draw_patterns(prod, cond, task.seed)
    eng = build_engine(prod, cond, active)
    centre = centre_cell(n)
    blocked = centre if cond.block else None
    forced = 1 if cond.forced_centre else 0  # forced-centre move 1, before the K random moves

    if random_bot or task.bot_key == "random":
        key = "random"
        p1 = botmod.RandomBot(stream(task.seed, "randombot-P1"))
        p2 = botmod.RandomBot(stream(task.seed, "randombot-P2"))
        engine_used = "none"
    else:
        key = task.bot_key or botmod.bot_key(n, task.strength, prod.rust is not None)
        # Both seats use the same bot type; separate instances, no shared state.
        p1 = botmod.make_bot(prod, key, active, calibration, task.budget_scale)
        p2 = botmod.make_bot(prod, key, active, calibration, task.budget_scale)
        engine_used = p1.engine_used
    seats = {"P1": p1, "P2": p2}

    # One seeded preference order over all cells per random opening move. Drawn up
    # front so the stream is identical in every condition (paired seeds).
    perms = opening_perms(task.seed, n, task.k)

    moves: list[tuple[int, int]] = []
    movers: list[str] = []
    redraws = 0
    centre_first = False
    double_turn = False
    full_board = False
    status = None
    error = ""
    max_move_ms = 0.0
    max_vmove_ms = 0.0
    max_moves = n * n + 5

    while eng.winner is None:
        legal = [(r, c) for r in range(n) for c in range(n) if eng.board[r][c] is None and (r, c) != blocked]
        if not legal:
            # Only reachable under BLOCK: all non-centre cells are full.
            winner, line, _s1, _s2 = _full_board_fn(prod, n)(eng.board, eng.DIRECTIONS, n)
            eng.winner, eng.winner_line = winner, line
            full_board = True
            break
        if len(moves) >= max_moves:
            status = "aborted"
            break
        player = eng.current_player
        ply = len(moves)
        if forced and ply == 0:
            mv = centre  # forced-centre conditions: P1 always opens in the centre
        elif ply < task.k + forced:
            mv = None
            for idx in perms[ply - forced]:
                cell = divmod(idx, n)
                if eng.board[cell[0]][cell[1]] is not None:
                    continue  # occupied: same in every condition
                if cell == blocked:
                    redraws += 1  # condition-specific redraw: take the next cell in the order
                    continue
                mv = cell
                break
        else:
            t0 = time.perf_counter()
            mv = seats[player].choose(eng.board, player, eng.moves_played, blocked)
            dt = time.perf_counter() - t0
            vdt = seats[player].last_virtual_s
            vdt = dt if vdt is None else vdt  # real clock (calibration only)
            max_move_ms = max(max_move_ms, dt * 1000.0)
            max_vmove_ms = max(max_vmove_ms, vdt * 1000.0)
            if vdt > task.move_time_limit_s:
                status = "bot_timeout"
                error = f"{vdt:.2f} s on the bot's clock at ply {ply}"
                break
            if dt > task.real_guard_s:
                status = "error"
                error = f"real-time guard: {dt:.1f} s at ply {ply}"
                break
            mv = tuple(mv) if mv is not None else None
            if mv not in legal:
                status = "error"
                error = f"illegal bot move {mv} at ply {ply}"
                break
        res = eng.deploy(*mv)
        if not res.get("success"):
            status = "error"
            error = f"engine rejected {mv} at ply {ply}"
            break
        moves.append(mv)
        movers.append(player)
        if ply == 0 and centre is not None and mv == centre:
            centre_first = True
            double_turn = res.get("extra_turns") == 2
        if res.get("connectionScores") is not None:
            full_board = True

    if status is None:
        result = {"P1": "P1_win", "P2": "P2_win", "DRAW": "draw"}.get(eng.winner, "error")
        if result == "error":
            status, error = "error", f"unexpected winner value {eng.winner!r}"
    if status is not None:
        result = status
        win_type, pattern_id = "none", ""
    else:
        owner = eng.board[moves[-1][0]][moves[-1][1]] if moves else None
        win_type, pattern_id = classify_win(prod, cond, eng, moves[-1], owner, active, full_board)

    return {
        "game_id": task.game_id,
        "condition_id": cond.cid,
        "board": f"{n}x{n}",
        "strength": task.strength,
        "bot_p1": key,
        "bot_p2": key,
        "engine_used": engine_used,
        "seed": task.seed,
        "random_opening_k": task.k,
        "active_patterns": "|".join(active),
        "banned_patterns": "|".join(banned),
        "first_player": "P1",
        "result": result,
        "win_type": win_type,
        "winning_pattern_id": pattern_id,
        "num_moves": len(moves),
        "centre_played_first_move": str(centre_first).lower(),
        "double_turn_triggered": str(double_turn).lower(),
        "move_sequence": " ".join(cell_name(r, c) for r, c in moves),
        "duration_ms": round((time.perf_counter() - t_start) * 1000.0, 1),
        "x_movers": " ".join("1" if p == "P1" else "2" for p in movers),
        "x_opening_redraws": redraws,
        "x_max_move_ms": round(max_move_ms, 1),
        "x_max_move_virtual_ms": round(max_vmove_ms, 1),
        "x_bot_key": key,
        "x_error": error,
    }


def task_to_dict(task: GameTask) -> dict:
    return asdict(task)
