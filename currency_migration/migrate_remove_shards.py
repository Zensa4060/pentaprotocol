"""Archive and convert every PentaShard balance, then remove the ``shards`` field.

Dry run by default: prints what would change and writes nothing.

    cd currency_migration
    MONGO_URI=... python migrate_remove_shards.py                 # dry run
    MONGO_URI=... python migrate_remove_shards.py --apply --confirm-db pentaprotocol

Per user that still has a ``shards`` field:

1. Copy the balance and the user's shard history (``economy_events`` shard
   rows, shard ``store_purchases``, CHRONICLE claim keys, shard-pack
   ``upi_payments``) into ``archived_pentashards``. Nothing is deleted.
2. Convert a positive balance to XP at ``config.XP_PER_SHARD``, capped so
   nobody gains more than ``config.MAX_LEVELS_GAINED`` levels.
3. Only after the archive write succeeded: remove ``shards`` from the user
   and set the ``pentashards_migrated`` marker. Users with the marker are
   skipped, so running the script twice never converts twice.

``rollback.py`` reverses it from the archive.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "backend"))

import config  # noqa: E402
from app.core.xp_curve import MAX_LEVEL, add_xp, total_xp  # noqa: E402


@dataclass
class Summary:
    run_id: str
    applied: bool
    users_seen: int = 0
    users_changed: int = 0
    shards_archived: int = 0
    xp_granted: int = 0
    capped_users: int = 0
    negative_balances: int = 0
    skipped_by_request: int = 0
    errors: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    chronicle_multi_claims: list[tuple[str, str, int]] = field(default_factory=list)
    shard_pack_payments: list[dict] = field(default_factory=list)


def _balance(raw) -> int:
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return int(raw)
    return 0


def xp_grant(level: int, xp: int, balance: int, *, xp_per_shard: int, max_levels: int) -> tuple[int, bool]:
    """XP to grant for ``balance`` shards, and whether the level cap cut it."""
    if balance <= 0:
        return 0, False
    level = max(1, int(level or 1))
    raw = balance * xp_per_shard
    target = min(MAX_LEVEL, level + max_levels)
    cap = max(0, total_xp(target, 0) - total_xp(level, xp))
    return min(raw, cap), raw > cap


async def _history(db, uid: str, user: dict) -> dict:
    claims = user.get("mission_claims") or {}
    return {
        "economy_events": await db.economy_events.find(
            {"user_id": uid, "kind": {"$in": list(config.SHARD_EVENT_KINDS)}}
        ).to_list(None),
        "store_purchases": await db.store_purchases.find(
            {"user_id": uid, "currency_type": "shards"}
        ).to_list(None),
        "chronicle_claim_keys": sorted(
            k for k in (claims if isinstance(claims, dict) else {}) if k.endswith(":perm_rank_legend")
        ),
        "shard_pack_payments": await db.upi_payments.find(
            {"user_id": uid, "currency_type": "shards"}
        ).to_list(None),
    }


async def migrate(
    db,
    *,
    apply: bool,
    xp_per_shard: int = config.XP_PER_SHARD,
    max_levels: int = config.MAX_LEVELS_GAINED,
    skip_users: Optional[set[str]] = None,
    now: Optional[datetime] = None,
) -> Summary:
    now = now or datetime.utcnow()
    skip_users = skip_users or set()
    summary = Summary(run_id=uuid.uuid4().hex[:12], applied=apply)
    archive = db[config.ARCHIVE_COLLECTION]
    if apply:
        await archive.create_index("user_id", unique=True)

    summary.shard_pack_payments = await db.upi_payments.find(
        {"currency_type": "shards"}, {"utr": 1, "user_id": 1, "status": 1, "amount": 1, "package_id": 1, "created_at": 1}
    ).sort("created_at", 1).to_list(None)

    cursor = db.users.find({"shards": {"$exists": True}, config.MIGRATED_MARKER: {"$exists": False}})
    async for user in cursor:
        summary.users_seen += 1
        uid = str(user["_id"])
        try:
            await _migrate_user(db, archive, user, uid, summary, apply=apply, xp_per_shard=xp_per_shard,
                                max_levels=max_levels, skip=uid in skip_users, now=now)
        except Exception as e:  # keep going; every failure is listed
            summary.errors.append(f"{uid}: {e!r}")
    return summary


async def _migrate_user(db, archive, user, uid, summary, *, apply, xp_per_shard, max_levels, skip, now) -> None:
    history = await _history(db, uid, user)
    chronicle = len(history["chronicle_claim_keys"])
    if chronicle > 1:
        summary.chronicle_multi_claims.append((uid, str(user.get("username")), chronicle))

    for attempt in range(3):
        balance = _balance(user.get("shards"))
        level, xp = int(user.get("level") or 1), int(user.get("xp") or 0)
        if skip:
            grant, capped = 0, False
        else:
            grant, capped = xp_grant(level, xp, balance, xp_per_shard=xp_per_shard, max_levels=max_levels)
        new_level, new_xp = add_xp(level, xp, grant)

        if not apply:
            break

        await archive.update_one(
            {"user_id": uid},
            {"$setOnInsert": {
                "user_id": uid,
                "username": user.get("username"),
                "balance": balance,
                "balance_raw": user.get("shards"),
                "history": history,
                "archived_at": now,
                "run_id": summary.run_id,
            }},
            upsert=True,
        )
        result = await db.users.update_one(
            {
                "_id": user["_id"],
                config.MIGRATED_MARKER: {"$exists": False},
                "level": user.get("level"),
                "xp": user.get("xp"),
                "shards": user.get("shards"),
            },
            {
                "$set": {
                    "level": new_level,
                    "xp": new_xp,
                    config.MIGRATED_MARKER: {
                        "at": now,
                        "run_id": summary.run_id,
                        "balance": balance,
                        "xp_granted": grant,
                        "level_before": level,
                        "xp_before": xp,
                    },
                },
                "$unset": {"shards": ""},
            },
        )
        if result.modified_count == 1:
            await archive.update_one(
                {"user_id": uid},
                {"$set": {"xp_granted": grant, "level_before": level, "xp_before": xp,
                          "level_after": new_level, "xp_after": new_xp, "migrated_at": now}},
            )
            break
        # The user changed under us (a match ended). Re-read and recompute.
        user = await db.users.find_one({"_id": user["_id"]})
        if user is None or config.MIGRATED_MARKER in user:
            return
    else:
        raise RuntimeError("user kept changing; not migrated, try again")

    summary.users_changed += 1 if apply else 0
    summary.shards_archived += max(balance, 0)
    summary.xp_granted += grant
    summary.capped_users += 1 if capped else 0
    summary.negative_balances += 1 if balance < 0 else 0
    summary.skipped_by_request += 1 if skip else 0
    note = " (capped)" if capped else ""
    note += " (no XP: on --skip-users list)" if skip else ""
    note += " (negative balance: archived, no XP)" if balance < 0 else ""
    summary.lines.append(
        f"{uid} {user.get('username')!s:<20} shards={balance:>8} -> +{grant:>7} XP  "
        f"level {level} -> {new_level}{note}"
    )


def print_summary(s: Summary) -> None:
    mode = "APPLIED" if s.applied else "DRY RUN (nothing written)"
    print(f"== migrate_remove_shards {mode}, run {s.run_id} ==")
    for line in s.lines:
        print(line)
    print()
    print(f"Users with a shards field:  {s.users_seen}")
    print(f"Users changed:              {s.users_changed}")
    print(f"Total shards archived:      {s.shards_archived}")
    print(f"Total XP granted:           {s.xp_granted}")
    print(f"Grants cut by level cap:    {s.capped_users}")
    print(f"Negative balances:          {s.negative_balances}")
    print(f"Skipped (--skip-users):     {s.skipped_by_request}")
    print(f"Errors:                     {len(s.errors)}")
    for e in s.errors:
        print(f"  ! {e}")
    if s.chronicle_multi_claims:
        print("\nCHRONICLE claimed more than once (each claim paid 10,000 shards; likely exploit):")
        for uid, name, n in s.chronicle_multi_claims:
            print(f"  {uid} {name}: {n} claims")
        print("Consider re-running with --skip-users for these accounts.")
    if s.shard_pack_payments:
        print("\nShard-pack UPI payments (handle each by hand; this script doesn't touch them):")
        for p in s.shard_pack_payments:
            print(f"  {p.get('created_at')} utr={p.get('utr')} user={p.get('user_id')} "
                  f"pack={p.get('package_id')} INR {p.get('amount')} status={p.get('status')}")


def _load_skip_users(path: Optional[str]) -> set[str]:
    if not path:
        return set()
    return {line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()}


async def _main(args) -> int:
    from motor.motor_asyncio import AsyncIOMotorClient

    uri = os.getenv("MONGO_URI") or os.getenv("MONGODB_URL")
    if not uri:
        print("Set MONGO_URI to a local or staging copy of the database.")
        return 2
    name = os.getenv("DATABASE_NAME", "pentaprotocol")
    if args.apply and args.confirm_db != name:
        print(f"--apply needs --confirm-db {name} (the database this would change).")
        return 2
    db = AsyncIOMotorClient(uri)[name]
    summary = await migrate(
        db,
        apply=args.apply,
        xp_per_shard=args.xp_per_shard,
        max_levels=args.max_levels,
        skip_users=_load_skip_users(args.skip_users),
    )
    print_summary(summary)
    return 1 if summary.errors else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    parser.add_argument("--confirm-db", help="name of the database, required with --apply")
    parser.add_argument("--xp-per-shard", type=int, default=config.XP_PER_SHARD)
    parser.add_argument("--max-levels", type=int, default=config.MAX_LEVELS_GAINED)
    parser.add_argument("--skip-users", help="file of user ids to archive without granting XP")
    sys.exit(asyncio.run(_main(parser.parse_args())))
