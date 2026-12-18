"""Experimental conditions, strengths, seeds and per-game pattern draws (spec section 5)."""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

MASTER_SEED = 20261218


@dataclass(frozen=True)
class Condition:
    cid: str
    board: int  # 5, 6 or 7
    penalty: bool  # live centre rule: centre first move -> opponent gets 2 turns
    block: bool  # research rule: centre cell unplayable for the whole game
    n_banned: int  # structural patterns banned for both players (Mindbreaker effect)
    description: str
    forced_centre: bool = False  # move 1 is always the centre; the K random moves start at move 2


CONDITIONS: dict[str, Condition] = {
    c.cid: c
    for c in [
        Condition("B5-FREE", 5, False, False, 0, "5x5, centre allowed, no penalty"),
        Condition("B5-PEN", 5, True, False, 0, "5x5, centre allowed with 2-turn penalty (live rule)"),
        Condition("B5-BLOCK", 5, False, True, 0, "5x5, centre blocked for the whole game"),
        Condition("B6-BASE", 6, False, False, 0, "6x6, live rules (no centre rule)"),
        Condition("B7-FREE", 7, False, False, 0, "7x7, centre allowed, no penalty"),
        Condition("B7-PEN", 7, True, False, 0, "7x7, centre with 2-turn penalty (live rule)"),
        Condition("B7-BLOCK", 7, False, True, 0, "7x7, centre blocked for the whole game"),
        Condition("B7-BAN2", 7, True, False, 2, "7x7, live rules + 2 random patterns banned"),
        # Design v2 (after the pilot): the centre-penalty question asked directly. P1's first move
        # is always the centre, then K random moves, then the bots.
        Condition("B5-FREE-C", 5, False, False, 0, "5x5, move 1 forced to the centre (C3), no penalty", True),
        Condition("B5-PEN-C", 5, True, False, 0, "5x5, move 1 forced to the centre (C3), 2-turn penalty", True),
        Condition("B7-FREE-C", 7, False, False, 0, "7x7, move 1 forced to the centre (D4), no penalty", True),
        Condition("B7-PEN-C", 7, True, False, 0, "7x7, move 1 forced to the centre (D4), 2-turn penalty", True),
        # Design v3 (see v3.py)
        *[Condition(f"B{b}-{'PEN' if pen else 'FREE'}-{t}", b, pen, False, 0, f"{b}x{b} design v3", True)
          for b in (5, 7) for t in ("CB", "ALL") for pen in (False, True)],
        *[Condition(f"B7-MB-{x}", 7, False, False, 0, "7x7 Mindbreaker") for x in ("H1E", "H1S", "H2E", "H2S")],
    ]
}

# The spec's 8 conditions, as run in the pilot and the timing sample.
PILOT_CONDITION_IDS = ["B5-FREE", "B5-PEN", "B5-BLOCK", "B6-BASE", "B7-FREE", "B7-PEN", "B7-BLOCK", "B7-BAN2"]
PILOT_CONDITIONS = {c: CONDITIONS[c] for c in PILOT_CONDITION_IDS}

# Full-run design v2. B5-PEN / B7-PEN are run only on the seeds whose random first move is the
# centre: on every other seed a PEN game is move-for-move the FREE game (no penalty can trigger).
FULL_CONDITION_IDS = ["B5-FREE", "B5-BLOCK", "B5-FREE-C", "B5-PEN-C", "B6-BASE",
                      "B7-FREE", "B7-BLOCK", "B7-BAN2", "B7-FREE-C", "B7-PEN-C", "B5-PEN", "B7-PEN"]
FULL_SUBSETS = {"B5-PEN": "centre_first", "B7-PEN": "centre_first"}
# Display order for tables and figures (the centre-first PEN subsets are reported separately).
DISPLAY_ORDER = ["B5-FREE", "B5-BLOCK", "B5-FREE-C", "B5-PEN-C", "B5-PEN", "B6-BASE",
                 "B7-FREE", "B7-BLOCK", "B7-BAN2", "B7-FREE-C", "B7-PEN-C", "B7-PEN"]

# (board) -> (lower strength, higher strength)
STRENGTHS: dict[int, tuple[str, str]] = {
    5: ("medium", "hard"),
    6: ("normal", "machine_god"),
    7: ("hard", "danger"),
}

BOARD_MODE = {5: "5x5", 6: "6x6", 7: "7x7"}


def strength_level(board: int, strength: str) -> str:
    lo, hi = STRENGTHS[board]
    if strength == lo:
        return "lower"
    if strength == hi:
        return "higher"
    raise ValueError(f"{strength!r} is not a strength for {board}x{board}")


def resolve_strength(board: int, level_or_name: str) -> str:
    if level_or_name in ("lower", "higher"):
        return STRENGTHS[board][0 if level_or_name == "lower" else 1]
    strength_level(board, level_or_name)
    return level_or_name


def game_seed(board: int, game_index: int, master: int = MASTER_SEED) -> int:
    """Seed for game ``game_index`` on ``board``.

    It does not depend on the condition (paired design: same patterns and same
    opening draws in every condition) or on the strength (so the strength
    comparison is paired too).
    """
    h = hashlib.sha256(f"pentaprotocol-fpa|{master}|{board}|{game_index}".encode()).digest()
    return int.from_bytes(h[:8], "big") >> 1


def stream(seed: int, purpose: str) -> random.Random:
    """Independent, platform-stable RNG stream for one purpose within a game."""
    return random.Random(f"{seed}:{purpose}")


def centre_cell(board: int):
    return (board // 2, board // 2) if board in (5, 7) else None


def opening_perms(seed: int, board: int, k: int) -> list[list[int]]:
    """One seeded preference order over all cells per random opening move (same in every
    condition, so openings are paired). The game takes the first free, playable cell."""
    rng = stream(seed, "opening")
    return [rng.sample(range(board * board), board * board) for _ in range(k)]


def first_random_cell(seed: int, board: int):
    """Cell of the first random opening move on an empty board without a blocked centre."""
    return divmod(opening_perms(seed, board, 1)[0][0], board)


def in_subset(subset: str | None, board: int, seed: int) -> bool:
    if not subset:
        return True
    if subset == "centre_first":
        return first_random_cell(seed, board) == centre_cell(board)
    raise ValueError(f"unknown subset {subset!r}")


def draw_patterns(prod, cond: Condition, seed: int) -> tuple[list[str], list[str]]:
    """Return (active pattern ids, banned pattern ids) for one game."""
    if cond.board == 5:
        p5 = prod.patterns5
        specials = stream(seed, "patterns").sample(list(p5.SPECIAL_PATTERN_NAMES_5), 3)
        # Same rule as patterns.pick_match_patterns_5 (3 of 4 specials + core), seeded.
        active = [p for p in p5.PATTERN_NAMES_5 if p in specials or p5.is_core_pattern(p)]
        return active, []
    if cond.board == 6:
        return list(prod.patterns6.PATTERN_NAMES_6), []
    names7 = list(prod.patterns7.PATTERN_NAMES_7)
    if cond.n_banned:
        specials = [p for p in names7 if p not in ("LINE", "DIAGONAL")]
        banned = stream(seed, "ban").sample(specials, cond.n_banned)
        banned = [p for p in names7 if p in banned]
        return [p for p in names7 if p not in banned], banned
    return names7, []
