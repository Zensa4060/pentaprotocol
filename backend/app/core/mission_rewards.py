"""Mission XP rewards and claim rules: the single source of truth.

Missions pay XP only (PentaShards were retired). Every mission id the web or
mobile app can show is listed here, with its XP. The web and mobile apps
display the same numbers from generated copies of this table; regenerate
them with ``python scripts/generate_mission_rewards.py`` after any change
(a test fails if they drift).

Sizing (spec section 6), relative to W, the XP of one ranked series win:

* W = 400 (a 3-1 series win: 150 base + 3 x 75 won + 1 x 25 lost).
* Daily missions pay 2W to 3W; weekly missions pay 8W to 12W. Harder
  missions sit at the top of each range.
* Permanent missions keep the amounts they paid before the change.
  CHRONICLE (``perm_rank_legend``) keeps its 200,000 XP.

Gate check: missions alone must not lift a brand-new account to level 5,
which unlocks ranked, within its first 24 hours. Level 5 needs 7,000 total
XP, so mission XP in an account's first 24 hours is capped at 6,000
(``NEW_ACCOUNT_MISSION_XP_CAP``).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Literal, Optional

MissionPeriod = Literal["daily", "weekly", "permanent"]
Difficulty = Literal["easy", "medium", "hard"]

RANKED_WIN_XP = 400  # W

DAILY_XP: dict[Difficulty, int] = {"easy": 2 * RANKED_WIN_XP, "medium": 1_000, "hard": 3 * RANKED_WIN_XP}
WEEKLY_XP: dict[Difficulty, int] = {"easy": 8 * RANKED_WIN_XP, "medium": 4_000, "hard": 12 * RANKED_WIN_XP}

MAX_CLAIMS_PER_PERIOD: dict[str, int] = {"daily": 4, "weekly": 4}

NEW_ACCOUNT_WINDOW = timedelta(hours=24)
NEW_ACCOUNT_MISSION_XP_CAP = 6_000

DAILY_MISSIONS: dict[str, Difficulty] = {
    "d_ranked_wins_2": "easy",
    "d_rulebreaker_wins_1": "easy",
    "d_hardbot_wins_1": "medium",
    "d_total_wins_3": "easy",
    "d_unranked_wins_2": "easy",
    "d_total_wins_5": "medium",
    "d_ranked_wins_3": "medium",
    "d_ranked_rulebreaker_wins_2": "hard",
    "d_bot_wins_2": "medium",
    "d_higher_elo_wins_1": "medium",
    "d_streak_ranked_2": "easy",
    "d_total_matches_3": "easy",
    "d_total_wins_2": "easy",
    "d_rulebreaker_wins_2": "hard",
    "d_ranked_wins_4": "hard",
}

WEEKLY_MISSIONS: dict[str, Difficulty] = {
    "w_ranked_wins_15": "hard",
    "w_higher_elo_wins_2": "medium",
    "w_total_wins_10": "easy",
    "w_rulebreaker_wins_5": "hard",
    "w_ranked_wins_12": "hard",
    "w_total_matches_25": "medium",
    "w_streak_ranked_5": "hard",
    "w_rulebreaker_ranked_4": "hard",
    # Mobile only.
    "w_total_wins_15": "medium",
    "w_total_matches_15": "easy",
}

PERMANENT_MISSION_XP: dict[str, int] = {
    "perm_level_5": 2_740,
    "perm_level_10": 9_617,
    "perm_level_15": 3_882,
    "perm_level_20": 3_718,
    "perm_level_25": 9_453,
    "perm_level_30": 3_062,
    "perm_level_40": 5_364,
    "perm_level_50": 7_666,
    "perm_level_60": 9_968,
    "perm_level_75": 1_335,
    "perm_level_90": 7_560,
    "perm_level_100": 8_401,
    "perm_level_125": 4_312,
    "perm_level_150": 791,
    "perm_level_180": 6_344,
    "perm_level_200": 6_306,
    "perm_level_250": 6_657,
    "perm_level_300": 1_116,
    "perm_level_350": 4_122,
    "perm_level_400": 4_649,
    "perm_level_450": 1_643,
    "perm_level_500": 9_124,
    "perm_level_600": 3_156,
    "perm_level_700": 5_225,
    "perm_level_800": 3_158,
    "perm_level_900": 3_569,
    "perm_level_1000": 6_128,
    "perm_rank_advanced": 9_129,
    "perm_rank_professional": 5_784,
    "perm_rank_emerald": 1_369,
    "perm_rank_master": 1_314,
    "perm_rank_legend": 200_000,
    "perm_ranked_winstreak_10": 8_158,
    "perm_ranked_wins_10": 3_767,
    "perm_ranked_wins_25": 930,
    "perm_ranked_wins_50": 1_816,
    "perm_ranked_wins_75": 4_930,
    "perm_ranked_wins_100": 4_556,
    "perm_ranked_wins_150": 9_208,
    "perm_ranked_wins_200": 9_746,
    "perm_ranked_wins_300": 6_213,
    "perm_ranked_wins_400": 3_612,
    "perm_ranked_wins_500": 3_037,
    "perm_total_wins_10": 9_207,  # mobile only
    "perm_total_wins_20": 7_501,
    "perm_total_wins_40": 4_954,
    "perm_total_wins_50": 7_256,  # mobile only
    "perm_total_wins_60": 2_008,
    "perm_total_wins_80": 761,
    "perm_total_wins_100": 2_763,
    "perm_total_wins_150": 6_711,
    "perm_total_wins_200": 887,
    "perm_ranked_play_25": 7_012,
    "perm_ranked_play_50": 2_843,
    "perm_ranked_play_100": 7_000,
    "perm_ranked_play_150": 505,
    "perm_ranked_play_200": 1_032,
    "perm_ranked_play_300": 5_507,
}

# ELO needed for each rank mission (same thresholds as ``profile.get_rank``).
RANK_MISSION_ELO: dict[str, int] = {
    "perm_rank_advanced": 500,
    "perm_rank_professional": 1000,
    "perm_rank_emerald": 1500,
    "perm_rank_master": 2000,
    "perm_rank_legend": 2500,
}

_LEVEL_MISSION = re.compile(r"perm_level_(\d+)")
_DATE_KEY = re.compile(r"\d{4}-\d{2}-\d{2}")

# Web clients send "all_time" for permanent missions and mobile clients send
# "permanent". Both mean the same one-time claim.
PERMANENT_PERIOD_KEYS = ("all_time", "permanent")


def mission_xp(mission_id: str) -> Optional[int]:
    """XP for a mission id, or None if the id isn't a known mission."""
    if mission_id in DAILY_MISSIONS:
        return DAILY_XP[DAILY_MISSIONS[mission_id]]
    if mission_id in WEEKLY_MISSIONS:
        return WEEKLY_XP[WEEKLY_MISSIONS[mission_id]]
    return PERMANENT_MISSION_XP.get(mission_id)


def mission_period(mission_id: str) -> Optional[MissionPeriod]:
    if mission_id in DAILY_MISSIONS:
        return "daily"
    if mission_id in WEEKLY_MISSIONS:
        return "weekly"
    if mission_id in PERMANENT_MISSION_XP:
        return "permanent"
    return None


def all_mission_xp() -> dict[str, int]:
    """Every mission id with its XP, for the generated client tables."""
    table = {mid: DAILY_XP[d] for mid, d in DAILY_MISSIONS.items()}
    table.update({mid: WEEKLY_XP[d] for mid, d in WEEKLY_MISSIONS.items()})
    table.update(PERMANENT_MISSION_XP)
    return table


def _parse_date_key(key: str) -> Optional[date]:
    if not _DATE_KEY.fullmatch(key or ""):
        return None
    try:
        return date.fromisoformat(key)
    except ValueError:
        return None


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def is_current_period_key(period: MissionPeriod, key: str, now: datetime) -> bool:
    """Is ``key`` the player's current day or week?

    Clients build keys from the player's local date, so any date within one
    day of the server's UTC date is accepted, which covers every time zone.
    """
    if period == "permanent":
        return key in PERMANENT_PERIOD_KEYS
    parsed = _parse_date_key(key)
    if parsed is None:
        return False
    today = now.date()
    nearby = (today - timedelta(days=1), today, today + timedelta(days=1))
    if period == "daily":
        return parsed in nearby
    return parsed.weekday() == 0 and parsed in {_monday(d) for d in nearby}


def claim_keys(period: MissionPeriod, key: str, mission_id: str) -> list[str]:
    """``mission_claims`` keys that mean this mission is already claimed.

    The first entry is the key a new claim is stored under.
    """
    if period == "permanent":
        return [f"permanent:{k}:{mission_id}" for k in PERMANENT_PERIOD_KEYS]
    return [f"{period}:{key}:{mission_id}"]


def permanent_requirement_met(mission_id: str, user: dict) -> bool:
    """Server-side check for missions the server can verify from the profile.

    Level and rank missions are checked. Win and match-count missions can't
    be checked yet and are trusted, as before.
    """
    match = _LEVEL_MISSION.fullmatch(mission_id)
    if match:
        return int(user.get("level") or 1) >= int(match.group(1))
    if mission_id in RANK_MISSION_ELO:
        return int(user.get("elo") or 0) >= RANK_MISSION_ELO[mission_id]
    return True
