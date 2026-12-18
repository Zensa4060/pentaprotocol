"""Mission XP rewards and claim checks (spec section 6)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from bson import ObjectId

from app.core import mission_rewards
from app.core.mission_rewards import NEW_ACCOUNT_MISSION_XP_CAP, mission_xp
from app.core.xp_curve import total_xp
from scripts.generate_mission_rewards import render, targets
from tests.helpers import make_user

REPO = Path(__file__).resolve().parents[2]


def today() -> str:
    return datetime.utcnow().date().isoformat()


def this_monday() -> str:
    d = datetime.utcnow().date()
    return (d - timedelta(days=d.weekday())).isoformat()


async def claim(client, period: str, key: str, mission_id: str):
    return await client.post("/api/profile/claim-mission", json={"period": period, "periodKey": key, "missionId": mission_id})


async def get_user(db, uid: str) -> dict:
    return await db.users.find_one({"_id": ObjectId(uid)})


# ── The table ────────────────────────────────────────────────────────────────


def test_daily_and_weekly_xp_sit_in_the_spec_ranges():
    w = mission_rewards.RANKED_WIN_XP
    assert w == 400
    for mid in mission_rewards.DAILY_MISSIONS:
        assert 2 * w <= mission_xp(mid) <= 3 * w, mid
    for mid in mission_rewards.WEEKLY_MISSIONS:
        assert 8 * w <= mission_xp(mid) <= 12 * w, mid
    assert mission_xp("d_ranked_wins_4") == 3 * w  # hard -> top of range
    assert mission_xp("d_total_wins_2") == 2 * w   # easy -> bottom
    assert mission_xp("perm_rank_legend") == 200_000
    assert mission_xp("x_unknown") is None


def test_generated_client_tables_match_the_backend_table():
    for path in targets():
        assert path.read_text(encoding="utf-8") == render(), (
            f"{path} is out of date: run python scripts/generate_mission_rewards.py"
        )


def test_every_mission_the_apps_show_has_a_reward():
    web = (REPO / "frontend/lib/missionsDefinitions.ts").read_text(encoding="utf-8")
    mobile = (REPO / "mobile/lib/missions.ts").read_text(encoding="utf-8")
    ids = set(re.findall(r'id: "((?:d|w|perm)_[a-z0-9_]+)"', web + mobile))
    assert ids, "no mission ids found"
    missing = {mid for mid in ids if mission_xp(mid) is None}
    assert not missing


# ── Claim checks ─────────────────────────────────────────────────────────────


async def test_claim_daily_pays_table_xp_and_no_shards(client, db, session):
    session.user_id = await make_user(db, legacy_shards=0)
    res = await claim(client, "daily", today(), "d_total_wins_3")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["xp_awarded"] == 800
    assert body["profile"]["shards"] == 0  # deprecated placeholder for old apps
    user = await get_user(db, session.user_id)
    assert (user["level"], user["xp"]) == (1, 800)
    assert user["shards"] == 0


async def test_same_claim_twice_pays_once(client, db, session):
    session.user_id = await make_user(db)
    await claim(client, "daily", today(), "d_total_wins_3")
    again = (await claim(client, "daily", today(), "d_total_wins_3")).json()
    assert again["already_claimed"] is True and again["xp_awarded"] == 0
    user = await get_user(db, session.user_id)
    assert total_xp(user["level"], user["xp"]) == 800


async def test_unknown_mission_is_rejected(client, db, session):
    session.user_id = await make_user(db)
    assert (await claim(client, "daily", today(), "d_made_up_mission")).status_code == 400


async def test_mission_in_the_wrong_period_is_rejected(client, db, session):
    session.user_id = await make_user(db)
    assert (await claim(client, "daily", today(), "w_total_wins_10")).status_code == 400


@pytest.mark.parametrize("key", ["anything", "2020-01-01", "daily-exploit-1"])
async def test_made_up_or_old_period_keys_are_rejected(client, db, session, key):
    session.user_id = await make_user(db)
    res = await claim(client, "daily", key, "d_total_wins_3")
    assert res.status_code == 400
    assert (await get_user(db, session.user_id))["xp"] == 0


async def test_neighbouring_dates_are_accepted_for_time_zones(client, db, session):
    session.user_id = await make_user(db)
    tomorrow = (datetime.utcnow().date() + timedelta(days=1)).isoformat()
    assert (await claim(client, "daily", tomorrow, "d_total_wins_3")).status_code == 200


async def test_weekly_key_must_be_this_weeks_monday(client, db, session):
    session.user_id = await make_user(db)
    not_monday = (datetime.fromisoformat(this_monday()) + timedelta(days=2)).date().isoformat()
    assert (await claim(client, "weekly", not_monday, "w_total_wins_10")).status_code == 400
    ok = await claim(client, "weekly", this_monday(), "w_total_wins_10")
    assert ok.status_code == 200
    assert ok.json()["xp_awarded"] == 3200


async def test_at_most_four_dailies_per_day(client, db, session):
    session.user_id = await make_user(db)
    ids = ["d_total_wins_2", "d_total_wins_3", "d_total_matches_3", "d_total_wins_5", "d_bot_wins_2"]
    codes = [(await claim(client, "daily", today(), mid)).status_code for mid in ids]
    assert codes == [200, 200, 200, 200, 409]


async def test_permanent_claim_on_web_and_mobile_keys_pays_once(client, db, session):
    session.user_id = await make_user(db)
    first = await claim(client, "permanent", "all_time", "perm_total_wins_20")
    second = await claim(client, "permanent", "permanent", "perm_total_wins_20")
    assert first.json()["xp_awarded"] == 7_501
    assert second.json()["already_claimed"] is True


async def test_level_mission_needs_the_level(client, db, session):
    session.user_id = await make_user(db, level=4)
    assert (await claim(client, "permanent", "all_time", "perm_level_5")).status_code == 400
    await db.users.update_one({"_id": ObjectId(session.user_id)}, {"$set": {"level": 5}})
    assert (await claim(client, "permanent", "all_time", "perm_level_5")).status_code == 200


async def test_chronicle_needs_2500_elo_and_pays_xp_only(client, db, session):
    session.user_id = await make_user(db, level=30, elo=2499, legacy_shards=0)
    assert (await claim(client, "permanent", "all_time", "perm_rank_legend")).status_code == 400
    await db.users.update_one({"_id": ObjectId(session.user_id)}, {"$set": {"elo": 2500}})
    res = await claim(client, "permanent", "all_time", "perm_rank_legend")
    assert res.json()["xp_awarded"] == 200_000
    assert (await get_user(db, session.user_id))["shards"] == 0  # no more +10,000 shards
    again = await claim(client, "permanent", "all_time:2", "perm_rank_legend")
    assert again.status_code == 400  # the old re-claim exploit


# ── New-account gate (ranked unlocks at level 5) ─────────────────────────────


async def test_new_account_mission_xp_is_capped_for_24_hours(client, db, session):
    session.user_id = await make_user(db, created_at=datetime.utcnow() - timedelta(hours=1))
    assert (await claim(client, "permanent", "all_time", "perm_total_wins_10")).status_code == 403  # 9,207 > cap
    for mid in ["d_total_wins_2", "d_total_wins_3", "d_total_matches_3", "d_total_wins_5"]:
        assert (await claim(client, "daily", today(), mid)).status_code == 200  # 3,400 XP
    assert (await claim(client, "weekly", this_monday(), "w_total_wins_10")).status_code == 403  # would pass 6,000
    user = await get_user(db, session.user_id)
    assert user["new_account_mission_xp"] == 3_400
    assert user["level"] < 5


async def test_gate_check_missions_alone_cannot_reach_level_5_in_24_hours(client, db, session):
    """Try every mission a new account could claim on day one."""
    session.user_id = await make_user(db, created_at=datetime.utcnow() - timedelta(minutes=5))
    attempts = [("daily", today(), mid) for mid in mission_rewards.DAILY_MISSIONS]
    attempts += [("weekly", this_monday(), mid) for mid in mission_rewards.WEEKLY_MISSIONS]
    attempts += [("permanent", "all_time", mid) for mid in mission_rewards.PERMANENT_MISSION_XP]
    for period, key, mid in attempts:
        await claim(client, period, key, mid)
    user = await get_user(db, session.user_id)
    assert total_xp(user["level"], user["xp"]) <= NEW_ACCOUNT_MISSION_XP_CAP < total_xp(5, 0)
    assert user["level"] < 5


async def test_older_accounts_are_not_capped(client, db, session):
    session.user_id = await make_user(db)  # created 30 days ago
    assert (await claim(client, "permanent", "all_time", "perm_total_wins_10")).json()["xp_awarded"] == 9_207


async def test_accounts_without_created_at_are_not_capped(client, db, session):
    session.user_id = await make_user(db)
    await db.users.update_one({"_id": ObjectId(session.user_id)}, {"$unset": {"created_at": ""}})
    assert (await claim(client, "permanent", "all_time", "perm_total_wins_10")).status_code == 200
