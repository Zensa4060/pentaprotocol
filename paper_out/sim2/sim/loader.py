"""Import the production rule engine and bots without side effects.

* ``app/routers/__init__.py`` imports every router (auth, rooms, payments...),
  which would pull in the MongoDB layer. We register a bare package object for
  ``app.routers`` so that only ``bot.py``, ``bot7.py`` and ``danger_bot7.py``
  are executed.
* ``app.core.security`` (JWT + dotenv) and ``app.core.rate_limit`` (Redis) are
  replaced by stubs that raise if called. The bot modules only use them inside
  the FastAPI route handlers, which the simulation never calls.
* The Rust engine is loaded from a byte-for-byte copy of the committed release
  build ``backend/rust_engine/target/release/penta_engine.dll`` (renamed to
  ``.pyd`` so CPython can import it). No Rust toolchain is installed here.

Nothing on disk under ``backend/`` is modified.
"""

from __future__ import annotations

import hashlib
import importlib
import shutil
import sys
import types
from dataclasses import dataclass

from . import vclock
from .paths import BACKEND_DIR, ENGINE_CACHE_DIR, PREBUILT_DLL


@dataclass
class Production:
    engine_mod: types.ModuleType  # app.game.engine
    bot: types.ModuleType  # app.routers.bot  (5x5 + 6x6 Python bots, router glue)
    bot7: types.ModuleType  # app.routers.bot7 (Python 7x7 Hard fallback)
    danger7: types.ModuleType  # app.routers.danger_bot7 (Python 7x7 Danger fallback)
    patterns5: types.ModuleType
    patterns6: types.ModuleType
    patterns7: types.ModuleType
    win5: types.ModuleType
    win6: types.ModuleType
    win7: types.ModuleType
    rust: types.ModuleType | None  # penta_engine, or None when unavailable
    rust_error: str | None
    dll_sha256: str | None


_LOADED: Production | None = None


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _guard(*_a, **_k):
    raise RuntimeError("research simulation must not call auth / rate-limit code")


def _install_stubs() -> None:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    importlib.import_module("app")  # empty package __init__
    importlib.import_module("app.core")  # empty package __init__

    if "app.core.security" not in sys.modules:
        sec = types.ModuleType("app.core.security")
        sec.decode_token = _guard
        sec.__research_stub__ = True
        sys.modules["app.core.security"] = sec
    if "app.core.rate_limit" not in sys.modules:
        rl = types.ModuleType("app.core.rate_limit")
        rl.build_rate_key = _guard
        rl.enforce_rate_limit = _guard
        rl.__research_stub__ = True
        sys.modules["app.core.rate_limit"] = rl
    if "app.routers" not in sys.modules:
        pkg = types.ModuleType("app.routers")
        pkg.__path__ = [str(BACKEND_DIR / "app" / "routers")]
        pkg.__package__ = "app.routers"
        pkg.__research_stub__ = True
        sys.modules["app.routers"] = pkg


def prepare_rust_copy() -> str | None:
    """Copy the prebuilt DLL to research/.engine/penta_engine.pyd. Returns its sha256."""
    if not PREBUILT_DLL.exists():
        return None
    ENGINE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    target = ENGINE_CACHE_DIR / "penta_engine.pyd"
    src_hash = sha256_file(PREBUILT_DLL)
    if not target.exists() or sha256_file(target) != src_hash:
        shutil.copyfile(PREBUILT_DLL, target)
    return src_hash


def load(use_rust: bool = True) -> Production:
    """Load production modules once per process and install the virtual clocks."""
    global _LOADED
    if _LOADED is not None:
        return _LOADED

    _install_stubs()

    rust = None
    rust_error = None
    dll_hash = None
    if use_rust:
        try:
            dll_hash = prepare_rust_copy()
            if dll_hash is None:
                raise ImportError(f"prebuilt engine not found at {PREBUILT_DLL}")
            if str(ENGINE_CACHE_DIR) not in sys.path:
                sys.path.insert(0, str(ENGINE_CACHE_DIR))
            rust = importlib.import_module("penta_engine")
            vclock.install_rust_clock(rust)
        except Exception as exc:  # fall back to the Python engines
            rust = None
            rust_error = f"{type(exc).__name__}: {exc}"
            sys.modules["penta_engine"] = None  # make bot.py take its fallback path
    else:
        rust_error = "disabled by --python-only"
        sys.modules["penta_engine"] = None

    bot = importlib.import_module("app.routers.bot")
    bot7 = importlib.import_module("app.routers.bot7")
    danger7 = importlib.import_module("app.routers.danger_bot7")
    vclock.install_python_clock(bot, bot7, danger7)

    _LOADED = Production(
        engine_mod=importlib.import_module("app.game.engine"),
        bot=bot,
        bot7=bot7,
        danger7=danger7,
        patterns5=importlib.import_module("app.core.patterns"),
        patterns6=importlib.import_module("app.core.patterns6"),
        patterns7=importlib.import_module("app.core.patterns7"),
        win5=importlib.import_module("app.core.win_checker"),
        win6=importlib.import_module("app.core.win_checker6"),
        win7=importlib.import_module("app.core.win_checker7"),
        rust=rust,
        rust_error=rust_error,
        dll_sha256=dll_hash,
    )
    return _LOADED
