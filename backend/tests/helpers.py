"""Helpers shared by the tests."""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

from bson import ObjectId


async def make_user(db, *, legacy_shards: int | None = None, **fields) -> str:
    """Insert a user. ``legacy_shards`` adds the old ``shards`` field (pre-migration doc)."""
    doc = {
        "_id": ObjectId(),
        "username": fields.pop("username", "player"),
        "email": "player@example.test",
        "level": 1,
        "xp": 0,
        "protocredits": 0,
        "purchased_items": [],
        "created_at": datetime.utcnow() - timedelta(days=30),
    }
    doc.update(fields)
    if legacy_shards is not None:
        doc["shards"] = legacy_shards
    await db.users.insert_one(doc)
    return str(doc["_id"])


MIGRATION_DIR = Path(__file__).resolve().parents[2] / "currency_migration"


def load_migration_module(name: str):
    """Import a script from ``currency_migration/`` (it isn't a package)."""
    if str(MIGRATION_DIR) not in sys.path:
        sys.path.insert(0, str(MIGRATION_DIR))
    module_name = f"currency_migration_{name}"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, MIGRATION_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def fail_on(monkeypatch, db, collection: str, method: str, exc: Exception) -> None:
    """Make ``db[collection].<method>`` raise ``exc``. Undo with ``monkeypatch.undo()``.

    Motor hands out a new collection object on every attribute access, so the
    patch goes on the class and checks the collection name.
    """
    cls = type(db[collection])
    real = getattr(cls, method)

    async def maybe_fail(self, *args, **kwargs):
        if self.name == collection:
            raise exc
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(cls, method, maybe_fail)
