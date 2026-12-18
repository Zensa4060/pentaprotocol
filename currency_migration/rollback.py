"""Undo migrate_remove_shards.py: put each archived shard balance back.

Dry run by default.

    cd currency_migration
    MONGO_URI=... python rollback.py                                   # dry run
    MONGO_URI=... python rollback.py --apply --confirm-db pentaprotocol
    MONGO_URI=... python rollback.py --apply --confirm-db pentaprotocol --keep-xp

For every user with the ``pentashards_migrated`` marker: restore ``shards``
to the archived balance and remove the XP the migration granted (unless
``--keep-xp``), then clear the marker. The archive document is kept and
stamped ``rolled_back_at``. Running it twice is safe.

Note: the backend no longer reads ``shards``, so a restored balance is only
useful together with a rollback of the code.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "backend"))

import config  # noqa: E402
from app.core.xp_curve import from_total_xp, total_xp  # noqa: E402


@dataclass
class RollbackSummary:
    applied: bool
    users_seen: int = 0
    users_restored: int = 0
    shards_restored: int = 0
    xp_removed: int = 0
    errors: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)


async def rollback(db, *, apply: bool, keep_xp: bool = False, now: Optional[datetime] = None) -> RollbackSummary:
    now = now or datetime.utcnow()
    summary = RollbackSummary(applied=apply)
    archive = db[config.ARCHIVE_COLLECTION]
    async for user in db.users.find({config.MIGRATED_MARKER: {"$exists": True}}):
        summary.users_seen += 1
        uid = str(user["_id"])
        try:
            await _rollback_user(db, archive, user, uid, summary, apply=apply, keep_xp=keep_xp, now=now)
        except Exception as e:
            summary.errors.append(f"{uid}: {e!r}")
    return summary


async def _rollback_user(db, archive, user, uid, summary, *, apply, keep_xp, now) -> None:
    for _ in range(3):
        marker = user.get(config.MIGRATED_MARKER) or {}
        archived = await archive.find_one({"user_id": uid}) or {}
        if "balance" in archived:
            balance = archived["balance"]
        elif "balance" in marker:
            balance = marker["balance"]
        else:
            raise RuntimeError("no archived balance found; not restored")
        granted = 0 if keep_xp else int(marker.get("xp_granted") or 0)
        level, xp = int(user.get("level") or 1), int(user.get("xp") or 0)
        new_level, new_xp = from_total_xp(total_xp(level, xp) - granted)
        if not apply:
            break
        result = await db.users.update_one(
            {"_id": user["_id"], config.MIGRATED_MARKER: {"$exists": True},
             "level": user.get("level"), "xp": user.get("xp")},
            {"$set": {"shards": balance, "level": new_level, "xp": new_xp},
             "$unset": {config.MIGRATED_MARKER: ""}},
        )
        if result.modified_count == 1:
            await archive.update_one({"user_id": uid}, {"$set": {"rolled_back_at": now}})
            break
        user = await db.users.find_one({"_id": user["_id"]})
        if user is None or config.MIGRATED_MARKER not in user:
            return
    else:
        raise RuntimeError("user kept changing; not restored, try again")

    summary.users_restored += 1 if apply else 0
    summary.shards_restored += max(int(balance or 0), 0)
    summary.xp_removed += granted
    summary.lines.append(f"{uid} {user.get('username')!s:<20} shards -> {balance:>8}  -{granted:>7} XP  "
                         f"level {level} -> {new_level}")


def print_summary(s: RollbackSummary) -> None:
    print(f"== rollback {'APPLIED' if s.applied else 'DRY RUN (nothing written)'} ==")
    for line in s.lines:
        print(line)
    print()
    print(f"Migrated users found: {s.users_seen}")
    print(f"Users restored:       {s.users_restored}")
    print(f"Shards restored:      {s.shards_restored}")
    print(f"XP removed:           {s.xp_removed}")
    print(f"Errors:               {len(s.errors)}")
    for e in s.errors:
        print(f"  ! {e}")


async def _main(args) -> int:
    from motor.motor_asyncio import AsyncIOMotorClient

    uri = os.getenv("MONGO_URI") or os.getenv("MONGODB_URL")
    if not uri:
        print("Set MONGO_URI to the database to restore.")
        return 2
    name = os.getenv("DATABASE_NAME", "pentaprotocol")
    if args.apply and args.confirm_db != name:
        print(f"--apply needs --confirm-db {name} (the database this would change).")
        return 2
    summary = await rollback(AsyncIOMotorClient(uri)[name], apply=args.apply, keep_xp=args.keep_xp)
    print_summary(summary)
    return 1 if summary.errors else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    parser.add_argument("--confirm-db", help="name of the database, required with --apply")
    parser.add_argument("--keep-xp", action="store_true", help="leave the XP the migration granted")
    sys.exit(asyncio.run(_main(parser.parse_args())))
