"""Shared test setup: an in-memory MongoDB and a small app with the routers under test.

No test touches a real database. ``mongomock-motor`` stands in for Motor.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Settings the app modules read at import time. Never real secrets.
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-used-anywhere-else")
os.environ.setdefault("ENV", "test")
# Economy detection writes audit rows through the app's global DB handle,
# which tests don't set up.
os.environ["FEATURE_ECONOMY_WATCH"] = "0"

import httpx  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

from app.core.auth_dep import get_current_user  # noqa: E402
from app.core.database import get_db_dep  # noqa: E402
from app.routers.auth import require_legal_accepted  # noqa: E402
from app.routers.profile import router as profile_router  # noqa: E402
from app.routers.store import router as store_router  # noqa: E402

# ``app.routers`` re-exports each router under its module's name, so fetch the
# module itself to patch its globals.
profile_module = sys.modules["app.routers.profile"]


@pytest.fixture
async def db():
    client = AsyncMongoMockClient()
    database = client["pentaprotocol_test"]
    await database.upi_payments.create_index("utr", unique=True)
    await database.protocredit_ledger.create_index("ref", unique=True)
    return database


class Session:
    """Which user the test app treats as signed in."""

    def __init__(self) -> None:
        self.user_id: str | None = None


@pytest.fixture
def session() -> Session:
    return Session()


@pytest.fixture
async def client(db, session, monkeypatch):
    app = FastAPI()
    app.include_router(store_router, prefix="/api/store")
    app.include_router(profile_router, prefix="/api/profile")

    async def _db():
        yield db

    def _user() -> str:
        assert session.user_id, "test forgot to sign a user in"
        return session.user_id

    app.dependency_overrides[get_db_dep] = _db
    app.dependency_overrides[require_legal_accepted] = _user
    app.dependency_overrides[get_current_user] = _user
    monkeypatch.setattr(profile_module, "get_db", lambda: db)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
