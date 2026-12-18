"""Credit a verified UPI payment with ProtoCredits, safely.

This replaces the manual Atlas edit. Ops verifies the UTR against the bank
statement, then runs ``scripts/credit_upi_payment.py``, which calls
``credit_upi_payment`` here.

Guarantees:

* **Atomic.** One single-document write adds the ProtoCredits *and* records
  the payment reference on the user (``protocredit_credits``). There's no
  state where the balance changed but the reference wasn't recorded.
* **Idempotent.** That write only matches a user who doesn't already hold
  the reference, so retries, double runs and parallel runs credit once.
  ``protocredit_ledger`` has a unique index on ``ref`` too.
* **Resumable.** The payment moves ``pending -> crediting -> paid``. If the
  process dies part-way, the row stays ``crediting`` (visible to ops) and
  running the script again finishes the job without crediting twice.
* **Never paid without credit.** A row is only marked ``paid`` after the
  credit write succeeded or was found already applied. If the user is gone,
  the row becomes ``credit_failed`` with a reason.

Nothing here reads or writes PentaShards. Legacy shard-pack rows are refused
and must be handled by hand.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.packs import PACKAGES

STATUS_PENDING = "pending"
STATUS_CREDITING = "crediting"
STATUS_PAID = "paid"
STATUS_FAILED = "credit_failed"

# Amount tolerance, same as ``/api/store/upi-submit``.
_AMOUNT_TOLERANCE_INR = 0.5


class CreditError(Exception):
    """The payment can't be credited. Nothing was changed."""


@dataclass
class CreditResult:
    utr: str
    user_id: str
    credits: int
    outcome: str  # "credited" | "already_credited" | "resumed"
    notes: list[str] = field(default_factory=list)


def payment_ref(utr: str) -> str:
    return f"upi:{utr}"


def credits_for_package(package_id: str) -> int:
    pkg = PACKAGES.get(package_id or "")
    if not pkg:
        raise CreditError(f"Unknown package {package_id!r}.")
    return int(pkg["credits"]) + int(pkg["bonus"])


async def ensure_credit_indexes(db) -> None:
    await db.protocredit_ledger.create_index([("ref", ASCENDING)], unique=True)
    await db.upi_payments.create_index([("utr", ASCENDING)], unique=True)


def _check_creditable(payment: dict) -> int:
    """Validate a payment row and return the ProtoCredits it is worth."""
    currency = payment.get("currency_type") or "protocredits"
    if currency != "protocredits":
        raise CreditError(
            f"This row is a {currency!r} purchase, not ProtoCredits. "
            "Shard packs are retired: handle it by hand (refund or goodwill credit)."
        )
    package_id = str(payment.get("package_id") or "")
    pkg = PACKAGES.get(package_id)
    if not pkg:
        raise CreditError(f"Unknown package {package_id!r}.")
    try:
        amount = float(payment.get("amount"))
    except (TypeError, ValueError):
        raise CreditError("The row has no valid amount.")
    if abs(amount - float(pkg["price"])) > _AMOUNT_TOLERANCE_INR:
        raise CreditError(
            f"The row says INR {amount:g} but the {package_id!r} pack costs INR {pkg['price']}. "
            "Check the bank statement and credit by hand if it's genuine."
        )
    return credits_for_package(package_id)


async def credit_upi_payment(
    db,
    utr: str,
    *,
    operator: str,
    now: Optional[datetime] = None,
) -> CreditResult:
    utr = (utr or "").strip()
    if not utr:
        raise CreditError("UTR is required.")
    now = now or datetime.utcnow()
    ref = payment_ref(utr)

    payment = await db.upi_payments.find_one({"utr": utr})
    if not payment:
        raise CreditError(f"No payment with UTR {utr!r}.")

    status = payment.get("status")
    if status == STATUS_PAID:
        if payment.get("credited_at"):
            return CreditResult(utr, str(payment.get("user_id")), int(payment.get("credited_amount") or 0), "already_credited")
        raise CreditError(
            "This row is marked paid but has no credit record. It was probably credited by hand "
            "in Atlas before this script existed. Check the user's balance; nothing was changed."
        )
    if status not in (STATUS_PENDING, STATUS_CREDITING):
        raise CreditError(f"This row's status is {status!r}; only pending rows can be credited.")

    credits = _check_creditable(payment)
    user_id = str(payment.get("user_id") or "")
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise CreditError(f"The row has an invalid user id {user_id!r}.")

    notes: list[str] = []
    resumed = status == STATUS_CREDITING
    if not resumed:
        claimed = await db.upi_payments.find_one_and_update(
            {"utr": utr, "status": STATUS_PENDING},
            {"$set": {
                "status": STATUS_CREDITING,
                "credit_started_at": now,
                "credit_operator": operator,
                "credit_amount": credits,
            }},
            return_document=ReturnDocument.AFTER,
        )
        if claimed is None:
            # Someone else moved it on between our read and this write.
            current = await db.upi_payments.find_one({"utr": utr}) or {}
            if current.get("status") == STATUS_PAID and current.get("credited_at"):
                return CreditResult(utr, user_id, int(current.get("credited_amount") or 0), "already_credited")
            if current.get("status") != STATUS_CREDITING:
                raise CreditError(f"The row changed to {current.get('status')!r} while crediting. Nothing was changed.")
            resumed = True
    if resumed:
        notes.append("Resumed a credit that had started earlier.")

    # The one write that moves money: add the ProtoCredits and record the
    # reference together, only if the reference isn't recorded yet.
    entry = {"ref": ref, "amount": credits, "at": now, "source": "upi", "operator": operator}
    result = await db.users.update_one(
        {"_id": oid, "protocredit_credits.ref": {"$ne": ref}},
        {"$inc": {"protocredits": credits}, "$push": {"protocredit_credits": entry}},
    )
    if result.modified_count != 1:
        user = await db.users.find_one({"_id": oid}, {"protocredit_credits": 1})
        if user is None:
            await db.upi_payments.update_one(
                {"utr": utr, "status": STATUS_CREDITING},
                {"$set": {"status": STATUS_FAILED, "credit_failed_at": now, "credit_failure": "user_not_found"}},
            )
            raise CreditError("The user no longer exists. The row is now 'credit_failed'; nothing was credited.")
        notes.append("The user already had this credit; it wasn't added again.")

    try:
        await db.protocredit_ledger.insert_one({
            "ref": ref,
            "user_id": user_id,
            "amount": credits,
            "kind": "upi_purchase",
            "utr": utr,
            "package_id": payment.get("package_id"),
            "amount_inr": payment.get("amount"),
            "operator": operator,
            "at": now,
        })
    except DuplicateKeyError:
        pass

    await db.upi_payments.update_one(
        {"utr": utr, "status": STATUS_CREDITING},
        {"$set": {
            "status": STATUS_PAID,
            "credited_at": now,
            "credited_amount": credits,
            "credited_by": operator,
        }},
    )

    try:
        from app.core import economy_watch
        await economy_watch.record_award(
            db,
            user_id=user_id,
            kind=economy_watch.KIND_PROTOCREDITS_PAID,
            amount=credits,
            source=f"upi:{payment.get('package_id')}",
        )
    except Exception:
        notes.append("Couldn't write the economy_events row (detection only; the credit is done).")

    return CreditResult(utr, user_id, credits, "resumed" if resumed else "credited", notes)
