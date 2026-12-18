"""ProtoCredit payment safety (spec section 8).

Covers the UTR submission endpoint, the credit step
(``app/services/upi_credit.py``) and the item purchase endpoint.
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime

import pytest
from bson import ObjectId

from app.core.packs import PACKAGES
from app.services import upi_credit
from app.services.upi_credit import CreditError, credit_upi_payment
from tests.helpers import fail_on, make_user

store_module = sys.modules["app.routers.store"]

PRO_CREDITS = PACKAGES["pro"]["credits"] + PACKAGES["pro"]["bonus"]


async def add_pending(db, user_id: str, utr: str = "412345678901", package_id: str = "pro", **extra) -> None:
    row = {
        "user_id": user_id,
        "utr": utr,
        "amount": PACKAGES[package_id]["price"],
        "package_id": package_id,
        "currency_type": "protocredits",
        "status": "pending",
        "created_at": datetime.utcnow(),
    }
    row.update(extra)
    await db.upi_payments.insert_one(row)


async def balance(db, user_id: str) -> int:
    return (await db.users.find_one({"_id": ObjectId(user_id)}))["protocredits"]


# ── UTR submission ───────────────────────────────────────────────────────────


async def test_submit_pro_pack_at_399_is_recorded_pending(client, db, session):
    session.user_id = await make_user(db)
    res = await client.post("/api/store/upi-submit", json={"utr": "412345678901", "amount": 399, "package_id": "pro"})
    assert res.status_code == 200
    row = await db.upi_payments.find_one({"utr": "412345678901"})
    assert row["status"] == "pending"
    assert row["currency_type"] == "protocredits"
    assert row["user_id"] == session.user_id


async def test_submit_old_pro_price_is_rejected(client, db, session):
    session.user_id = await make_user(db)
    res = await client.post("/api/store/upi-submit", json={"utr": "412345678901", "amount": 349, "package_id": "pro"})
    assert res.status_code == 400
    assert await db.upi_payments.count_documents({}) == 0


async def test_submit_shard_pack_is_gone(client, db, session):
    session.user_id = await make_user(db)
    res = await client.post(
        "/api/store/upi-submit",
        json={"utr": "412345678901", "amount": 25, "package_id": "starter", "currency_type": "shards"},
    )
    assert res.status_code == 410
    assert "retired" in res.json()["detail"]
    assert await db.upi_payments.count_documents({}) == 0


async def test_submit_unknown_currency_is_rejected(client, db, session):
    session.user_id = await make_user(db)
    res = await client.post(
        "/api/store/upi-submit",
        json={"utr": "412345678901", "amount": 49, "package_id": "starter", "currency_type": "gems"},
    )
    assert res.status_code == 400


async def test_submit_same_utr_twice_is_rejected(client, db, session):
    session.user_id = await make_user(db)
    body = {"utr": "412345678901", "amount": 49, "package_id": "starter"}
    assert (await client.post("/api/store/upi-submit", json=body)).status_code == 200
    second = await client.post("/api/store/upi-submit", json=body)
    assert second.status_code == 400
    assert await db.upi_payments.count_documents({}) == 1


async def test_submit_utr_race_returns_400_not_500(client, db, session, monkeypatch):
    """Two submissions both pass the find_one check; the unique index stops the second."""
    session.user_id = await make_user(db)
    await add_pending(db, "someone-else", utr="412345678901", package_id="starter")
    cls = type(db.upi_payments)
    real_find_one = cls.find_one

    async def miss(self, *args, **kwargs):
        if self.name == "upi_payments":
            return None
        return await real_find_one(self, *args, **kwargs)

    monkeypatch.setattr(cls, "find_one", miss)
    res = await client.post("/api/store/upi-submit", json={"utr": "412345678901", "amount": 49, "package_id": "starter"})
    monkeypatch.undo()
    assert res.status_code == 400
    assert res.json()["detail"] == "This UTR has already been submitted."
    assert await db.upi_payments.count_documents({}) == 1


# ── Credit step ──────────────────────────────────────────────────────────────


async def test_normal_purchase_credits_once_with_ledger(db):
    uid = await make_user(db, protocredits=10)
    await add_pending(db, uid)

    result = await credit_upi_payment(db, "412345678901", operator="ops")

    assert result.outcome == "credited"
    assert result.credits == PRO_CREDITS
    assert await balance(db, uid) == 10 + PRO_CREDITS
    row = await db.upi_payments.find_one({"utr": "412345678901"})
    assert row["status"] == "paid"
    assert row["credited_amount"] == PRO_CREDITS
    assert row["credited_by"] == "ops"
    ledger = await db.protocredit_ledger.find({"ref": "upi:412345678901"}).to_list(None)
    assert len(ledger) == 1 and ledger[0]["amount"] == PRO_CREDITS
    user = await db.users.find_one({"_id": ObjectId(uid)})
    assert [c["ref"] for c in user["protocredit_credits"]] == ["upi:412345678901"]


async def test_retry_of_same_purchase_does_not_credit_twice(db):
    uid = await make_user(db)
    await add_pending(db, uid)
    await credit_upi_payment(db, "412345678901", operator="ops")

    again = await credit_upi_payment(db, "412345678901", operator="ops")

    assert again.outcome == "already_credited"
    assert await balance(db, uid) == PRO_CREDITS
    assert await db.protocredit_ledger.count_documents({}) == 1


async def test_two_simultaneous_credits_of_same_utr_credit_once(db):
    uid = await make_user(db)
    await add_pending(db, uid)

    results = await asyncio.gather(
        credit_upi_payment(db, "412345678901", operator="ops-a"),
        credit_upi_payment(db, "412345678901", operator="ops-b"),
        return_exceptions=True,
    )

    assert not [r for r in results if isinstance(r, Exception) and not isinstance(r, CreditError)]
    assert await balance(db, uid) == PRO_CREDITS
    assert await db.protocredit_ledger.count_documents({}) == 1
    assert (await db.upi_payments.find_one({"utr": "412345678901"}))["status"] == "paid"


async def test_purchase_on_new_user_without_shard_field(db):
    uid = await make_user(db)
    await add_pending(db, uid)
    await credit_upi_payment(db, "412345678901", operator="ops")
    user = await db.users.find_one({"_id": ObjectId(uid)})
    assert user["protocredits"] == PRO_CREDITS
    assert "shards" not in user


async def test_purchase_on_old_user_doc_with_shard_field(db):
    uid = await make_user(db, legacy_shards=10_000, protocredits=5)
    await add_pending(db, uid)
    await credit_upi_payment(db, "412345678901", operator="ops")
    user = await db.users.find_one({"_id": ObjectId(uid)})
    assert user["protocredits"] == 5 + PRO_CREDITS
    assert user["shards"] == 10_000  # untouched: the credit path never reads or writes it


async def test_pending_purchase_from_before_migration_completes_after_it(db):
    """A pending row from before the change (no currency_type field, old user doc)."""
    from tests.helpers import load_migration_module

    uid = await make_user(db, legacy_shards=300)
    await add_pending(db, uid, package_id="plus")
    await db.upi_payments.update_one({"utr": "412345678901"}, {"$unset": {"currency_type": ""}})

    migration = load_migration_module("migrate_remove_shards")
    await migration.migrate(db, apply=True)
    assert "shards" not in await db.users.find_one({"_id": ObjectId(uid)})

    result = await credit_upi_payment(db, "412345678901", operator="ops")
    assert result.outcome == "credited"
    assert await balance(db, uid) == PACKAGES["plus"]["credits"] + PACKAGES["plus"]["bonus"]


async def test_failure_in_the_middle_leaves_visible_state_and_resumes(db, monkeypatch):
    uid = await make_user(db)
    await add_pending(db, uid)
    fail_on(monkeypatch, db, "protocredit_ledger", "insert_one", ConnectionError("network dropped"))
    with pytest.raises(ConnectionError):
        await credit_upi_payment(db, "412345678901", operator="ops")

    row = await db.upi_payments.find_one({"utr": "412345678901"})
    assert row["status"] == "crediting"  # visible to ops, not marked paid
    assert await balance(db, uid) == PRO_CREDITS  # the credit itself was one atomic write

    monkeypatch.undo()
    result = await credit_upi_payment(db, "412345678901", operator="ops")

    assert result.outcome == "resumed"
    assert await balance(db, uid) == PRO_CREDITS  # not credited a second time
    assert (await db.upi_payments.find_one({"utr": "412345678901"}))["status"] == "paid"
    assert await db.protocredit_ledger.count_documents({}) == 1


async def test_failure_before_the_credit_write_credits_nothing(db, monkeypatch):
    uid = await make_user(db)
    await add_pending(db, uid)

    fail_on(monkeypatch, db, "users", "update_one", ConnectionError("network dropped"))
    with pytest.raises(ConnectionError):
        await credit_upi_payment(db, "412345678901", operator="ops")
    monkeypatch.undo()

    assert await balance(db, uid) == 0
    assert (await db.upi_payments.find_one({"utr": "412345678901"}))["status"] == "crediting"
    assert (await credit_upi_payment(db, "412345678901", operator="ops")).outcome == "resumed"
    assert await balance(db, uid) == PRO_CREDITS


async def test_deleted_user_marks_row_failed_not_paid(db):
    await add_pending(db, str(ObjectId()))
    with pytest.raises(CreditError):
        await credit_upi_payment(db, "412345678901", operator="ops")
    assert (await db.upi_payments.find_one({"utr": "412345678901"}))["status"] == upi_credit.STATUS_FAILED


async def test_legacy_shard_pack_row_is_refused(db):
    uid = await make_user(db)
    await add_pending(db, uid, package_id="starter", currency_type="shards", amount=25)
    with pytest.raises(CreditError, match="handle it by hand"):
        await credit_upi_payment(db, "412345678901", operator="ops")
    assert await balance(db, uid) == 0
    assert (await db.upi_payments.find_one({"utr": "412345678901"}))["status"] == "pending"


async def test_amount_mismatch_is_refused(db):
    uid = await make_user(db)
    await add_pending(db, uid, amount=349)
    with pytest.raises(CreditError, match="costs") as refused:
        await credit_upi_payment(db, "412345678901", operator="ops")
    assert await balance(db, uid) == 0
    str(refused.value).encode("cp1252")  # the ops script prints this on a Windows console


async def test_row_paid_by_hand_before_the_script_is_not_credited_again(db):
    uid = await make_user(db, protocredits=PRO_CREDITS)
    await add_pending(db, uid, status="paid")
    with pytest.raises(CreditError, match="by hand"):
        await credit_upi_payment(db, "412345678901", operator="ops")
    assert await balance(db, uid) == PRO_CREDITS


# ── Item purchase ────────────────────────────────────────────────────────────


def _in_rotation(monkeypatch, *item_ids: str) -> None:
    monkeypatch.setattr(store_module, "_rotation_allowed_item_ids", lambda rot: set(item_ids))


async def test_purchase_item_debits_protocredits_only(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "theme_space")
    session.user_id = await make_user(db, protocredits=3000, legacy_shards=700)
    res = await client.post("/api/store/purchase-item", json={"item_id": "theme_space", "price": 2099})
    assert res.status_code == 200
    user = await db.users.find_one({"_id": ObjectId(session.user_id)})
    assert user["protocredits"] == 3000 - 2099
    assert user["shards"] == 700  # untouched
    assert "theme_space" in user["purchased_items"]
    rows = await db.store_purchases.find({}).to_list(None)
    assert [(r["currency_type"], r["amount_spent"]) for r in rows] == [("protocredits", 2099)]


async def test_old_client_shard_price_is_ignored(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "coin_bundle_wraith_king")
    session.user_id = await make_user(db, protocredits=299)
    res = await client.post(
        "/api/store/purchase-item",
        json={"item_id": "coin_bundle_wraith_king", "price": 299, "shard_price": 50},
    )
    assert res.status_code == 200
    assert await balance(db, session.user_id) == 0


async def test_purchase_item_with_wrong_price_is_rejected(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "space_grid")
    session.user_id = await make_user(db, protocredits=5000)
    res = await client.post("/api/store/purchase-item", json={"item_id": "space_grid", "price": 1599})
    assert res.status_code == 400
    assert await balance(db, session.user_id) == 5000


async def test_purchase_item_insufficient_balance(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "digital_rain")
    session.user_id = await make_user(db, protocredits=100)
    res = await client.post("/api/store/purchase-item", json={"item_id": "digital_rain", "price": 499})
    assert res.status_code == 400
    assert res.json()["detail"] == "Insufficient ProtoCredits."
    assert await balance(db, session.user_id) == 100


async def test_parallel_purchases_cannot_overspend(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "digital_rain", "arcade")
    session.user_id = await make_user(db, protocredits=499)
    results = await asyncio.gather(
        client.post("/api/store/purchase-item", json={"item_id": "digital_rain", "price": 499}),
        client.post("/api/store/purchase-item", json={"item_id": "arcade", "price": 499}),
    )
    assert sorted(r.status_code for r in results) == [200, 400]
    assert await balance(db, session.user_id) == 0


async def test_same_item_bought_twice_in_parallel_charges_once(client, db, session, monkeypatch):
    _in_rotation(monkeypatch, "digital_rain")
    session.user_id = await make_user(db, protocredits=2000)
    results = await asyncio.gather(*[
        client.post("/api/store/purchase-item", json={"item_id": "digital_rain", "price": 499}) for _ in range(2)
    ])
    assert sorted(r.status_code for r in results) == [200, 400]
    assert await balance(db, session.user_id) == 2000 - 499
