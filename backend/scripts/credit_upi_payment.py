"""Credit a verified UPI payment with ProtoCredits (replaces editing Atlas by hand).

Run from the ``backend`` folder with the database URI in the environment
(``MONGO_URI``, plus ``DATABASE_NAME`` if it isn't ``pentaprotocol``):

    # What is waiting? Lists pending, half-finished and failed rows, and any
    # legacy shard-pack rows that need handling by hand.
    python scripts/credit_upi_payment.py --list

    # Check one UTR first (default is a dry run: nothing changes).
    python scripts/credit_upi_payment.py --utr 412345678901

    # Credit it after checking the bank statement.
    python scripts/credit_upi_payment.py --utr 412345678901 --apply --operator yourname

Running ``--apply`` twice for the same UTR is safe: the second run reports
"already credited". If a run is interrupted, run it again to finish.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

from app.services import upi_credit  # noqa: E402


def _db():
    uri = os.getenv("MONGO_URI") or os.getenv("MONGODB_URL")
    if not uri:
        sys.exit("Set MONGO_URI to the database you mean to change.")
    client = AsyncIOMotorClient(uri)
    return client[os.getenv("DATABASE_NAME", "pentaprotocol")]


async def _list(db) -> None:
    query = {"status": {"$in": [upi_credit.STATUS_PENDING, upi_credit.STATUS_CREDITING, upi_credit.STATUS_FAILED]}}
    rows = await db.upi_payments.find(query).sort("created_at", 1).to_list(None)
    if not rows:
        print("Nothing waiting.")
        return
    for r in rows:
        currency = r.get("currency_type") or "protocredits"
        flag = "  <- legacy shard pack: handle by hand" if currency != "protocredits" else ""
        print(
            f"{r.get('created_at')}  {r.get('status'):<13}  utr={r.get('utr')}  "
            f"user={r.get('user_id')}  pack={r.get('package_id')}  INR {r.get('amount')}  {currency}{flag}"
        )


async def _check(db, utr: str) -> None:
    row = await db.upi_payments.find_one({"utr": utr})
    if not row:
        sys.exit(f"No payment with UTR {utr!r}.")
    print(f"Row: status={row.get('status')} user={row.get('user_id')} pack={row.get('package_id')} "
          f"INR {row.get('amount')} currency={row.get('currency_type') or 'protocredits'}")
    try:
        credits = upi_credit._check_creditable(row)
    except upi_credit.CreditError as e:
        sys.exit(f"Can't credit: {e}")
    print(f"Dry run: would add {credits} ProtoCredits. Re-run with --apply --operator <name> to credit.")


async def _apply(db, utr: str, operator: str) -> None:
    await upi_credit.ensure_credit_indexes(db)
    try:
        result = await upi_credit.credit_upi_payment(db, utr, operator=operator)
    except upi_credit.CreditError as e:
        sys.exit(f"Not credited: {e}")
    print(f"{result.outcome}: {result.credits} ProtoCredits for user {result.user_id} (UTR {result.utr}).")
    for note in result.notes:
        print(f"  note: {note}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="list rows waiting for a credit")
    parser.add_argument("--utr", help="the UTR to credit")
    parser.add_argument("--apply", action="store_true", help="actually credit (default is a dry run)")
    parser.add_argument("--operator", help="your name, recorded on the credit")
    args = parser.parse_args()

    if not (args.list or args.utr):
        parser.print_help()
        return
    if args.apply and not args.operator:
        sys.exit("--apply needs --operator <name>.")
    asyncio.run(_run(args))


async def _run(args) -> None:
    db = _db()
    if args.list:
        await _list(db)
    elif args.apply:
        await _apply(db, args.utr.strip(), args.operator)
    else:
        await _check(db, args.utr.strip())


if __name__ == "__main__":
    main()
