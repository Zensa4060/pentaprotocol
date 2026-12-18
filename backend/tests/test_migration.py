"""currency_migration/migrate_remove_shards.py and rollback.py (spec section 5)."""
from __future__ import annotations

from datetime import datetime

from bson import ObjectId

from app.core.xp_curve import total_xp
from tests.helpers import load_migration_module, make_user

migration = load_migration_module("migrate_remove_shards")
rollback = load_migration_module("rollback")
config = load_migration_module("config")


async def get_user(db, uid: str) -> dict:
    return await db.users.find_one({"_id": ObjectId(uid)})


async def seed(db) -> dict[str, str]:
    users = {
        "small": await make_user(db, username="small", legacy_shards=50, level=3, xp=100),
        "big": await make_user(db, username="big", legacy_shards=10_000, level=40, xp=0),
        "zero": await make_user(db, username="zero", legacy_shards=0),
        "negative": await make_user(db, username="negative", legacy_shards=-200),
        "new": await make_user(db, username="new"),  # created after the change: no field
    }
    await db.economy_events.insert_one(
        {"user_id": users["big"], "kind": "shards_earned", "amount": 10_000, "source": "mission:perm_rank_legend"})
    await db.store_purchases.insert_one(
        {"user_id": users["big"], "item_id": "theme_space", "currency_type": "shards", "amount_spent": 700})
    await db.users.update_one({"_id": ObjectId(users["big"])}, {"$set": {"mission_claims": {
        "permanent:all_time:perm_rank_legend": True, "permanent:x:perm_rank_legend": True}}})
    await db.upi_payments.insert_one({"user_id": users["small"], "utr": "999999999999", "amount": 25,
                                      "package_id": "starter", "currency_type": "shards", "status": "pending",
                                      "created_at": datetime.utcnow()})
    return users


async def test_xp_grant_is_capped_at_two_levels():
    grant, capped = migration.xp_grant(40, 0, 10_000, xp_per_shard=10, max_levels=2)
    assert capped
    assert grant == total_xp(42, 0) - total_xp(40, 0)
    assert migration.xp_grant(3, 100, 50, xp_per_shard=10, max_levels=2) == (500, False)
    assert migration.xp_grant(3, 0, 0, xp_per_shard=10, max_levels=2) == (0, False)
    assert migration.xp_grant(3, 0, -5, xp_per_shard=10, max_levels=2) == (0, False)


async def test_dry_run_changes_nothing(db):
    users = await seed(db)
    before = await db.users.find({}).to_list(None)

    summary = await migration.migrate(db, apply=False)

    assert await db.users.find({}).to_list(None) == before
    assert await db[config.ARCHIVE_COLLECTION].count_documents({}) == 0
    assert summary.users_seen == 4
    assert summary.users_changed == 0
    assert summary.xp_granted == 500 + total_xp(42, 0) - total_xp(40, 0)
    assert [p["utr"] for p in summary.shard_pack_payments] == ["999999999999"]
    assert summary.chronicle_multi_claims == [(users["big"], "big", 2)]


async def test_apply_archives_then_converts_and_removes_the_field(db):
    users = await seed(db)

    summary = await migration.migrate(db, apply=True)

    assert summary.errors == []
    assert summary.users_changed == 4
    assert summary.shards_archived == 10_050
    small = await get_user(db, users["small"])
    assert "shards" not in small
    assert (small["level"], small["xp"]) == (3, 600)
    assert small[config.MIGRATED_MARKER]["xp_granted"] == 500
    big = await get_user(db, users["big"])
    assert big["level"] == 42 and big["xp"] == 0  # capped: exactly two levels
    negative = await get_user(db, users["negative"])
    assert negative[config.MIGRATED_MARKER]["xp_granted"] == 0
    assert "shards" not in await get_user(db, users["zero"])
    assert config.MIGRATED_MARKER not in await get_user(db, users["new"])

    archived = await db[config.ARCHIVE_COLLECTION].find_one({"user_id": users["big"]})
    assert archived["balance"] == 10_000
    assert len(archived["history"]["economy_events"]) == 1
    assert len(archived["history"]["store_purchases"]) == 1
    assert len(archived["history"]["chronicle_claim_keys"]) == 2
    assert (await db[config.ARCHIVE_COLLECTION].find_one({"user_id": users["negative"]}))["balance"] == -200
    # Shard-pack payment rows are listed, never touched.
    assert (await db.upi_payments.find_one({"utr": "999999999999"}))["status"] == "pending"


async def test_running_twice_does_not_convert_twice(db):
    users = await seed(db)
    await migration.migrate(db, apply=True)
    after_first = await get_user(db, users["small"])

    second = await migration.migrate(db, apply=True)

    assert second.users_seen == 0 and second.xp_granted == 0
    assert await get_user(db, users["small"]) == after_first
    assert await db[config.ARCHIVE_COLLECTION].count_documents({}) == 4


async def test_skip_users_are_archived_without_xp(db):
    users = await seed(db)
    await migration.migrate(db, apply=True, skip_users={users["big"]})
    big = await get_user(db, users["big"])
    assert (big["level"], big["xp"]) == (40, 0)
    assert "shards" not in big
    assert (await db[config.ARCHIVE_COLLECTION].find_one({"user_id": users["big"]}))["balance"] == 10_000


async def test_rollback_restores_balances_and_removes_granted_xp(db):
    users = await seed(db)
    await migration.migrate(db, apply=True)
    # The player keeps playing after the migration.
    await db.users.update_one({"_id": ObjectId(users["small"])}, {"$inc": {"xp": 250}})

    dry = await rollback.rollback(db, apply=False)
    assert dry.users_restored == 0
    assert "shards" not in await get_user(db, users["small"])

    summary = await rollback.rollback(db, apply=True)

    assert summary.errors == []
    assert summary.users_restored == 4
    small = await get_user(db, users["small"])
    assert small["shards"] == 50
    assert (small["level"], small["xp"]) == (3, 350)  # 100 + 250 played; the 500 granted removed
    assert config.MIGRATED_MARKER not in small
    big = await get_user(db, users["big"])
    assert (big["shards"], big["level"], big["xp"]) == (10_000, 40, 0)
    assert (await get_user(db, users["negative"]))["shards"] == -200
    assert (await db[config.ARCHIVE_COLLECTION].find_one({"user_id": users["big"]}))["rolled_back_at"]

    again = await rollback.rollback(db, apply=True)
    assert again.users_seen == 0


async def test_rollback_keep_xp(db):
    users = await seed(db)
    await migration.migrate(db, apply=True)
    await rollback.rollback(db, apply=True, keep_xp=True)
    small = await get_user(db, users["small"])
    assert (small["shards"], small["level"], small["xp"]) == (50, 3, 600)


async def test_summary_prints_on_a_windows_console(db, capsys):
    """The summary must encode in cp1252 (the default Windows console). It once
    crashed there on the rupee sign while listing shard-pack payments."""
    await seed(db)
    summary = await migration.migrate(db, apply=False)
    migration.print_summary(summary)
    out = capsys.readouterr().out
    assert "Shard-pack UPI payments" in out and "INR 25" in out
    out.encode("cp1252")  # raises UnicodeEncodeError if a non-cp1252 character slips in
