"""Account level curve, shared by match rewards, missions and scripts."""
from __future__ import annotations

MAX_LEVEL = 1000


def xp_for_level(level: int) -> int:
    """XP needed to go from ``level`` to ``level + 1``: 1000 + (level - 1) * 500.

    Level 1->2 needs 1000, level 2->3 needs 1500, and so on.
    """
    if level <= 0:
        return 1000
    return 1000 + (level - 1) * 500


def add_xp(current_level: int, current_xp: int, gained_xp: int) -> tuple[int, int]:
    level = current_level if current_level else 1
    rem = current_xp + gained_xp
    while level < MAX_LEVEL and rem >= xp_for_level(level):
        rem -= xp_for_level(level)
        level += 1
    if level >= MAX_LEVEL:
        level = MAX_LEVEL
        rem = 0
    return min(level, MAX_LEVEL), rem


def total_xp(level: int, xp: int) -> int:
    """Total XP earned to stand at ``level`` with ``xp`` into it."""
    level = max(1, int(level or 1))
    return sum(xp_for_level(lv) for lv in range(1, level)) + max(0, int(xp or 0))


def from_total_xp(total: int) -> tuple[int, int]:
    """Inverse of ``total_xp``."""
    return add_xp(1, 0, max(0, int(total)))
