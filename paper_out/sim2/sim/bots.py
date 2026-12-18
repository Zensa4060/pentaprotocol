"""Research wrappers around the production bots.

Each wrapper:
* builds the production bot with the game's active pattern set, exactly as the
  ``/bot/move`` route does (``app/routers/bot.py``), but calls it in-process;
* switches the virtual clock to this bot's calibrated step before each call,
  so the bot's time budget becomes a fixed amount of work (see vclock.py);
* hides the blocked centre (BLOCK conditions) in the board the bot sees.

The bots return only a move, not move scores, so the spec's "random
tie-break" cannot be applied; variety comes from the random opening moves.
"""

from __future__ import annotations

import json
import random

from . import vclock
from .paths import CALIBRATION_FILE

BLOCKER = "X"  # neutral occupied cell for Python bots: neither P1 nor P2

# bot key -> (board, strength, engine, clock)
BOT_TABLE = {
    "py5_medium": (5, "medium", "python", "python"),
    "py5_hard": (5, "hard", "python", "python"),
    "rust6_normal": (6, "normal", "rust", "rust"),
    "rust6_machine_god": (6, "machine_god", "rust", "rust"),
    "rust7_hard": (7, "hard", "rust", "rust"),
    "rust7_danger": (7, "danger", "rust", "rust"),
    "py6_normal": (6, "normal", "python", "python"),
    "py6_machine_god": (6, "machine_god", "python", "python"),
    "py7_hard": (7, "hard", "python", "python"),
    "py7_danger": (7, "danger", "python", "python"),
}

# Display names (what the spec calls each bot) and production class used.
BOT_LABEL = {
    "py5_medium": "Python BotEngine medium (depth 4, 1.0 s)",
    "py5_hard": "Python BotEngine hard (depth 8, 1.0 s)",
    "rust6_normal": "RustHardBot6 = 6x6 'normal' (depth 5, 1.0 s)",
    "rust6_machine_god": "RustMachineGodBot6 (depth 8, 1.0 s)",
    "rust7_hard": "RustHardBot7 (depth 6, 1.0 s)",
    "rust7_danger": "RustDangerBot7 (depth 10/11, 1.5 s)",
    "py6_normal": "Python BotEngine6 normal (fallback)",
    "py6_machine_god": "Python BotEngine6 machine_god (fallback)",
    "py7_hard": "Python Bot7Engine hard (fallback)",
    "py7_danger": "Python DangerBot7Engine (fallback)",
}


def bot_key(board: int, strength: str, rust_available: bool) -> str:
    if board == 5:
        return f"py5_{strength}"
    prefix = "rust" if rust_available else "py"
    return f"{prefix}{board}_{strength}"


def load_calibration(path=CALIBRATION_FILE) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _other(p: str) -> str:
    return "P2" if p == "P1" else "P1"


class Bot:
    """Common interface: ``choose(board_2d, player, moves_played, blocked_centre)``."""

    key: str
    engine_used: str

    def __init__(self, key: str, calib: dict | None, budget_scale: float = 1.0):
        """``calib``: this bot's calibration entry (``calls_per_sec`` and optional
        phase ``buckets``), or None for the real clock (calibration only)."""
        self.key = key
        _board, _strength, self.engine_used, self.clock = BOT_TABLE[key]
        self.calib = calib
        self.budget_scale = budget_scale

    def rate_for(self, moves_played: int) -> float:
        for bk in self.calib.get("buckets") or []:
            if bk["lo"] <= moves_played <= bk["hi"] and bk.get("calls_per_sec"):
                return bk["calls_per_sec"]
        return self.calib["calls_per_sec"]

    def _set_clock(self, moves_played: int) -> None:
        if self.calib is None:
            vclock.set_real()  # calibration only
            return
        # A step of 1/(rate * scale) seconds per clock read means the bot's
        # budget of B seconds is spent after B * rate * scale reads, where rate
        # is the calibrated reads-per-second for this phase of the game.
        per_sec = self.rate_for(moves_played) * self.budget_scale
        if self.clock == "python":
            vclock.set_virtual_python(1.0 / per_sec)
        else:
            vclock.set_virtual_rust(round(vclock.qpc_frequency() / per_sec))

    # Virtual seconds the last choose() spent on the bot's own clock (None on the
    # real clock). The game applies the spec's per-move limit to this value.
    last_virtual_s = None

    def choose(self, board, player, moves_played, blocked_centre=None):
        self._set_clock(moves_played)
        view = [list(row) for row in board]
        if blocked_centre is not None:
            r, c = blocked_centre
            view[r][c] = self.blocked_marker(player)
        py0, qpc0 = vclock.PY_CLOCK.calls, vclock.QPC.calls
        mv = self._choose(view, player, _other(player), moves_played)
        if self.calib is None:
            self.last_virtual_s = None
        else:  # reads x step: exact and repeatable. Only the bot's own clock is read.
            self.last_virtual_s = ((vclock.PY_CLOCK.calls - py0) * vclock.PY_CLOCK.step
                                   + (vclock.QPC.calls - qpc0) * vclock.QPC.step_ticks / vclock.qpc_frequency())
        return mv

    # Python bots treat any non-None value as occupied and only count "P1"/"P2"
    # as stones, so a neutral marker blocks the cell without phantom wins.
    def blocked_marker(self, player):
        return BLOCKER

    def _choose(self, view, me, opp, moves_played):  # pragma: no cover
        raise NotImplementedError


class Py5Bot(Bot):
    def __init__(self, prod, key, active, calib, budget_scale=1.0):
        super().__init__(key, calib, budget_scale)
        self.difficulty = BOT_TABLE[key][1]
        structural = [p for p in active if p not in ("LINE", "DIAGONAL")]
        pats = prod.patterns5.generate_all_patterns_5(structural)
        self.eng = prod.bot.BotEngine(pats)
        # BotEngine draws its Zobrist keys from the *global* random module at
        # construction; replace them with fixed keys so runs are reproducible.
        zr = random.Random("research-zobrist-5x5")
        self.eng.zobrist = [[zr.getrandbits(64) for _ in range(3)] for _ in range(25)]

    def _choose(self, view, me, opp, moves_played):
        return self.eng.choose(view, me, opp, self.difficulty, False)


class RustBot(Bot):
    """Rust engines map any cell value other than the two player names to empty,
    so there is no neutral marker. Under BLOCK the centre is shown as an
    opponent stone (the bot's own lines through it are correctly dead; the
    opponent's look one stone further along). Same bias for both seats."""

    def blocked_marker(self, player):
        return _other(player)


class Rust6Bot(RustBot):
    def __init__(self, prod, key, active, calib, budget_scale=1.0):
        super().__init__(key, calib, budget_scale)
        pats6 = prod.patterns6.generate_all_patterns_6()
        cls = prod.rust.RustMachineGodBot6 if BOT_TABLE[key][1] == "machine_god" else prod.rust.RustHardBot6
        self.eng = cls(pats6)

    def _choose(self, view, me, opp, moves_played):
        return self.eng.choose(view, me, opp, moves_played)


class Rust7Bot(RustBot):
    def __init__(self, prod, key, active, calib, budget_scale=1.0):
        super().__init__(key, calib, budget_scale)
        pats7 = prod.patterns7.generate_all_patterns_7(list(active))
        self.danger = BOT_TABLE[key][1] == "danger"
        self.eng = (prod.rust.RustDangerBot7 if self.danger else prod.rust.RustHardBot7)(pats7)

    def _choose(self, view, me, opp, moves_played):
        if self.danger:
            return self.eng.choose(view, me, opp, moves_played, False)
        return self.eng.choose(view, me, opp, "hard", moves_played, False)


class Py6Bot(Bot):
    def __init__(self, prod, key, active, calib, budget_scale=1.0):
        super().__init__(key, calib, budget_scale)
        self.difficulty = BOT_TABLE[key][1]
        self.eng = prod.bot.BotEngine6(prod.patterns6.generate_all_patterns_6())
        zr = random.Random("research-zobrist-6x6")
        self.eng.zobrist = [[zr.getrandbits(64) for _ in range(3)] for _ in range(36)]

    def _choose(self, view, me, opp, moves_played):
        return self.eng.choose(view, me, opp, self.difficulty)


class Py7Bot(Bot):
    def __init__(self, prod, key, active, calib, budget_scale=1.0):
        super().__init__(key, calib, budget_scale)
        pats7 = prod.patterns7.generate_all_patterns_7(list(active))
        self.danger = BOT_TABLE[key][1] == "danger"
        # Bot7Engine re-seeds the global random module with a fixed seed itself.
        self.eng = prod.danger7.DangerBot7Engine(pats7) if self.danger else prod.bot7.Bot7Engine(pats7)

    def _choose(self, view, me, opp, moves_played):
        if self.danger:
            return self.eng.choose(view, me, opp, moves_played, False)
        return self.eng.choose(view, me, opp, "hard", moves_played, False)


class RandomBot(Bot):
    """Uniform random legal moves from a seeded stream. Tests only."""

    def __init__(self, rng: random.Random):
        self.key = "random"
        self.engine_used = "none"
        self.rng = rng
        self.last_virtual_s = 0.0

    def choose(self, board, player, moves_played, blocked_centre=None):
        cells = [
            (r, c)
            for r in range(len(board))
            for c in range(len(board))
            if board[r][c] is None and (r, c) != blocked_centre
        ]
        return self.rng.choice(cells) if cells else None


def make_bot(prod, key, active, calibration, budget_scale=1.0, real_clock=False):
    entry = None if real_clock else calibration["bots"][key]
    board, _s, engine, _c = BOT_TABLE[key]
    if engine == "rust" and prod.rust is None:
        raise RuntimeError(f"{key} needs the Rust engine, which is unavailable: {prod.rust_error}")
    cls = {
        (5, "python"): Py5Bot,
        (6, "rust"): Rust6Bot,
        (7, "rust"): Rust7Bot,
        (6, "python"): Py6Bot,
        (7, "python"): Py7Bot,
    }[(board, engine)]
    return cls(prod, key, active, entry, budget_scale)
