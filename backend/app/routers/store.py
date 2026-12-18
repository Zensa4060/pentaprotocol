from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.core.database import get_db_dep
from app.routers.auth import get_current_user, require_legal_accepted
from app.core import security_audit as audit
from app.core.legacy_compat import SHARDS_GONE_DETAIL
from app.core.packs import PACKAGES
from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError
from datetime import datetime
import logging
import re
import random
import time

logger = logging.getLogger("pentaprotocol.store")

router = APIRouter()

# ── UPI / bank-QR payment submission ─────────────────────────────────────────
#
# The user scans the posted QR, pays with any UPI app, and returns to the
# store with a bank reference number (UTR — 6–22 digits depending on bank).
# We record the submission as ``pending`` here. Ops cross-checks it against
# the bank settlement report and credits it with
# ``scripts/credit_upi_payment.py`` (see ``app/services/upi_credit.py``).
#
# The duplicate-UTR check is the core anti-fraud guard on this endpoint:
# two accounts cannot claim the same UTR.

_DUPLICATE_UTR_DETAIL = "This UTR has already been submitted."


class UpiSubmitRequest(BaseModel):
    utr: str = Field(min_length=6, max_length=64)
    amount: float = Field(gt=0)
    package_id: str = Field(min_length=2, max_length=32)
    # Clients still send this. "protocredits" is the only value accepted.
    currency_type: str = Field(default="protocredits", max_length=16)


@router.post("/upi-submit")
async def upi_submit(
    req: UpiSubmitRequest,
    user_id: str = Depends(require_legal_accepted),
    db=Depends(get_db_dep),
):
    utr = req.utr.strip()
    if not utr or len(utr) < 6:
        raise HTTPException(status_code=400, detail="Invalid UTR.")

    currency_type = (req.currency_type or "protocredits").strip().lower()
    if currency_type == "shards":
        # Old app builds still offer PentaShard packs.
        raise HTTPException(status_code=410, detail=SHARDS_GONE_DETAIL)
    if currency_type != "protocredits":
        raise HTTPException(status_code=400, detail="Invalid currency type.")

    pkg = PACKAGES.get(req.package_id)
    if not pkg:
        raise HTTPException(status_code=400, detail="Invalid package.")

    # Server-side amount check — user-submitted amount must match the
    # canonical package price. The real verification happens when ops
    # compares to the bank statement, but rejecting obvious mismatches
    # now keeps the pending queue clean.
    if abs(float(req.amount) - float(pkg["price"])) > 0.5:
        audit.log_event(
            event_type=audit.EVENT_PAYMENT_FAIL,
            severity=audit.SEVERITY_WARN,
            user_id=user_id,
            meta={
                "gateway":  "upi",
                "reason":   "amount_mismatch",
                "expected": pkg["price"],
                "got":      req.amount,
                "package":  req.package_id,
            },
        )
        raise HTTPException(status_code=400, detail="Amount does not match package price.")

    existing = await db["upi_payments"].find_one({"utr": utr})
    if existing:
        raise HTTPException(status_code=400, detail=_DUPLICATE_UTR_DETAIL)

    try:
        await db["upi_payments"].insert_one({
            "user_id":       user_id,
            "utr":           utr,
            "amount":        req.amount,
            "package_id":    req.package_id,
            "currency_type": currency_type,
            "status":        "pending",
            "created_at":    datetime.utcnow(),
        })
    except DuplicateKeyError:
        # Two submissions of the same UTR raced past the find_one above. The
        # unique index on ``utr`` let exactly one of them in.
        raise HTTPException(status_code=400, detail=_DUPLICATE_UTR_DETAIL)

    audit.log_event(
        event_type=audit.EVENT_PAYMENT_START,
        user_id=user_id,
        meta={
            "gateway":       "upi",
            "package_id":    req.package_id,
            "currency_type": currency_type,
            "amount":        req.amount,
        },
    )

    return {"message": "Payment submitted for verification. Credits will be added within a few hours."}


# ── Cosmetic item purchase (pure in-game currency — no gateway) ──────────────

class PurchaseItemRequest(BaseModel):
    # Old app builds also send ``shard_price``. Pydantic ignores unknown
    # fields, so those requests still validate (see core/legacy_compat.py).
    item_id: str = Field(min_length=2, max_length=64)
    price: int = Field(ge=0, le=50000)


# Prices in ProtoCredits. The themes, the Space and Pixel boards and the
# Wraith King coin used to cost ProtoCredits plus PentaShards; they keep only
# their ProtoCredit price.
_ITEM_PRICE_OVERRIDES: dict[str, int] = {
    # ── Banners ──────────────────────────────────────────────────────────────
    "digital_rain":    499,
    "lightsaber_duel": 499,
    "arcade":          499,
    "hyperdrive":      499,
    "northern_lights": 499,
    "void_collapse":   499,
    "lava_flow":       499,
    "particle_web":    499,
    "ink_drop":        499,
    "thunder_storm":   499,
    "neon_pulse":      499,
    "deep_sea":        499,
    "prismatic_light": 499,
    "sand_dunes":      499,
    "ember_phoenix":   499,
    "crystal_cave":    499,
    "hacker_terminal": 499,
    "tidal_surge":     499,
    "solar_wind":      499,
    "lava_lamp":       499,
    "theme_space": 2099,
    "theme_pixel": 2099,
    "space_grid": 900,
    "pixel_grid": 900,
    "coin_bundle_wraith_king": 299,
}


def _item_display_name(item_id: str) -> str:
    return item_id.replace("_", " ").title()


def _canonical_item_price(item_id: str) -> int:
    """ProtoCredit price of an item, or -1 if the item isn't sold."""
    if item_id in _ITEM_PRICE_OVERRIDES:
        return _ITEM_PRICE_OVERRIDES[item_id]
    if item_id.endswith("_grid"):
        return 1599
    if item_id.startswith("piece_"):
        return 599
    return -1


# ── Daily store rotation (server-enforced) ───────────────────────────────────
#
# The store features a small, randomly-selected set of cosmetics that rotates
# every 24h: 1 theme, 2 boards, 2 banners. The selection is deterministic per
# UTC day (seeded by the day index) so every client — web and the rotation
# endpoint and the purchase gate — agrees without any stored state. Items NOT
# in the current rotation cannot be purchased (see ``purchase_item``); they are
# still browsable in the frontend's display-only "All Skins" gallery.

ROTATION_PERIOD_SECONDS = 86_400

# Purchasable pools (item ids only). Mirror of the frontend catalog.
_ROTATION_THEME_POOL: list[str] = ["theme_space", "theme_pixel"]
_ROTATION_BOARD_POOL: list[str] = [
    "red_grid", "ice_grid", "glacier_grid", "bloodmoon_grid", "egypt_grid",
    "synthwave_grid", "matrix_grid", "arcane_grid", "bio_grid", "forge_grid",
    "void_grid", "space_grid", "pixel_grid", "tokyo_grid",
]
_ROTATION_BANNER_POOL: list[str] = [
    "digital_rain", "lightsaber_duel", "arcade", "hyperdrive", "northern_lights",
    "void_collapse", "lava_flow", "particle_web", "ink_drop", "thunder_storm",
    "neon_pulse", "deep_sea", "prismatic_light", "sand_dunes", "ember_phoenix",
    "crystal_cave", "hacker_terminal", "tidal_surge", "solar_wind", "lava_lamp",
]

# Pairings used to expand a rotated item into the full set of ids a purchase of
# that item legitimately touches. Theme bundles buy {theme + board}; board
# bundles buy {board + piece}.
_THEME_BOARD: dict[str, str] = {
    "theme_space": "space_grid",
    "theme_pixel": "pixel_grid",
}
_BOARD_PIECE: dict[str, str] = {
    "red_grid":       "piece_flame_skull",
    "ice_grid":       "piece_snowflake_shard",
    "glacier_grid":   "piece_glacier_shard",
    "bloodmoon_grid": "piece_bloodmoon_sigils",
    "egypt_grid":     "piece_egypt_sigils",
    "synthwave_grid": "piece_synthwave_sigils",
    "matrix_grid":    "piece_matrix_sigils",
    "arcane_grid":    "piece_arcane_sigils",
    "bio_grid":       "piece_bio_sigils",
    "forge_grid":     "piece_forge_sigils",
    "void_grid":      "piece_void_sigils",
    "space_grid":     "piece_space_sigils",
    "pixel_grid":     "piece_pixel_sigils",
    "tokyo_grid":     "piece_tokyo_sigils",
}


def _current_rotation(now: float | None = None) -> dict:
    """Deterministic per-UTC-day rotation: 1 theme, 2 boards, 2 banners."""
    epoch = int(now if now is not None else time.time())
    day_index = epoch // ROTATION_PERIOD_SECONDS
    rng = random.Random(day_index)
    theme = rng.choice(_ROTATION_THEME_POOL)
    boards = rng.sample(_ROTATION_BOARD_POOL, 2)
    banners = rng.sample(_ROTATION_BANNER_POOL, 2)
    expires_epoch = (day_index + 1) * ROTATION_PERIOD_SECONDS
    return {
        "theme": theme,
        "boards": boards,
        "banners": banners,
        "expires_epoch": expires_epoch,
    }


def _rotation_allowed_item_ids(rot: dict) -> set[str]:
    """Every item id purchasable under the given rotation (incl. paired pieces)."""
    allowed: set[str] = set()
    theme = rot["theme"]
    allowed.add(theme)
    board_for_theme = _THEME_BOARD.get(theme)
    if board_for_theme:
        allowed.add(board_for_theme)
        piece = _BOARD_PIECE.get(board_for_theme)
        if piece:
            allowed.add(piece)
    for board in rot["boards"]:
        allowed.add(board)
        piece = _BOARD_PIECE.get(board)
        if piece:
            allowed.add(piece)
    for banner in rot["banners"]:
        allowed.add(banner)
    return allowed


@router.get("/rotation")
async def store_rotation():
    rot = _current_rotation()
    return {
        "theme": rot["theme"],
        "boards": rot["boards"],
        "banners": rot["banners"],
        "expires_at": datetime.utcfromtimestamp(rot["expires_epoch"]).isoformat() + "Z",
    }


@router.post("/purchase-item")
async def purchase_item(
    req: PurchaseItemRequest,
    user_id: str = Depends(require_legal_accepted),
    db=Depends(get_db_dep),
):
    if not re.fullmatch(r"[a-z0-9_]{2,64}", req.item_id):
        raise HTTPException(status_code=400, detail="Malformed item id.")
    canonical_price = _canonical_item_price(req.item_id)
    if canonical_price < 0:
        raise HTTPException(status_code=400, detail="Unknown item id.")
    if req.price != canonical_price:
        raise HTTPException(status_code=400, detail="Invalid price for item.")
    # Only items in the current 24h store rotation may be purchased. Free
    # bot-reward claims use the dedicated /api/profile/claim-* endpoints and
    # are unaffected by this gate.
    if req.item_id not in _rotation_allowed_item_ids(_current_rotation()):
        raise HTTPException(status_code=400, detail="Item not available in the current store rotation.")
    try:
        oid = ObjectId(user_id)
    except InvalidId:
        raise HTTPException(status_code=400, detail="Malformed user id.")
    # Debit and grant in one conditional write. The filter re-checks the
    # balance and ownership at write time, so two parallel purchases can't
    # overspend the balance or charge twice for the same item.
    debit_filter: dict = {"_id": oid, "purchased_items": {"$ne": req.item_id}}
    if req.price > 0:
        debit_filter["protocredits"] = {"$gte": req.price}
    result = await db["users"].update_one(
        debit_filter,
        {
            "$inc":      {"protocredits": -req.price},
            "$addToSet": {"purchased_items": req.item_id},
        },
    )
    if result.modified_count != 1:
        user = await db["users"].find_one({"_id": oid}, {"protocredits": 1, "purchased_items": 1})
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        if req.item_id in (user.get("purchased_items") or []):
            raise HTTPException(status_code=400, detail="Item already owned.")
        raise HTTPException(status_code=400, detail="Insufficient ProtoCredits.")

    if req.price > 0:
        await db["store_purchases"].insert_one({
            "user_id": user_id,
            "item_id": req.item_id,
            "item_name": _item_display_name(req.item_id),
            "purchased_at": datetime.utcnow(),
            "source": "in-game-store",
            "currency_type": "protocredits",
            "amount_spent": req.price,
        })

    return {"ok": True}
