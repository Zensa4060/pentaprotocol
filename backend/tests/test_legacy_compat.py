"""Old app builds keep working after the shard removal (spec section 7)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from bson import ObjectId

from app.core.legacy_compat import LEGACY_REMOVE_AFTER, LEGACY_USER_FIELDS
from app.core.packs import PACKAGES
from app.routers.auth import serialize_user

profile_module = sys.modules["app.routers.profile"]
REPO = Path(__file__).resolve().parents[2]


def _user(**fields) -> dict:
    return {"_id": ObjectId(), "username": "player", **fields}


def test_profile_payload_keeps_shards_zero_for_old_apps():
    assert profile_module._serialize_user(_user())["shards"] == 0


def test_profile_payload_never_shows_a_real_old_balance():
    assert profile_module._serialize_user(_user(shards=12_345))["shards"] == 0


def test_auth_payload_keeps_shards_zero_for_old_apps():
    assert serialize_user(_user())["shards"] == 0
    assert serialize_user(_user(shards=500))["shards"] == 0


def test_placeholder_is_documented_with_a_removal_date():
    assert LEGACY_USER_FIELDS == {"shards": 0}
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", LEGACY_REMOVE_AFTER)


def _web_packs() -> dict[str, int]:
    src = (REPO / "frontend/components/Storescreen.tsx").read_text(encoding="utf-8")
    return {m[0]: int(m[1]) for m in re.findall(r'\{ id: "(\w+)",\s+credits: \d+,\s+price: (\d+)', src)}


def _mobile_packs() -> dict[str, int]:
    src = (REPO / "mobile/lib/store/catalog.ts").read_text(encoding="utf-8")
    return {m[0]: int(m[1]) for m in re.findall(r'\{ id: "(\w+)", credits: \d+, priceInr: (\d+)', src)}


def test_web_and_mobile_pack_prices_match_the_server():
    server = {pid: pkg["price"] for pid, pkg in PACKAGES.items()}
    assert _web_packs() == server
    assert _mobile_packs() == server


def _canonical(item_id: str) -> int:
    store_module = sys.modules["app.routers.store"]
    return store_module._canonical_item_price(item_id)


def test_web_item_prices_match_the_server():
    """Web prices the server would reject made purchases fail (audit R5)."""
    src = (REPO / "frontend/components/Storescreen.tsx").read_text(encoding="utf-8")
    bundles = re.findall(r'boardId: "(\w+)", pieceId: "(\w+)".*?boardPrice: (\d+), piecePrice: (\d+)', src)
    assert len(bundles) >= 9
    for board, piece, board_price, piece_price in bundles:
        assert _canonical(board) == int(board_price), board
        assert _canonical(piece) == int(piece_price), piece
    banners = re.findall(r'\{ id: "(\w+)",[^\n]*?price: (\d+), component:', src)
    assert len(banners) >= 20
    for banner, price in banners:
        assert _canonical(banner) == int(price), banner
    # Theme bundles: the client splits the bundle price 70 / 30 into theme and board.
    themes = re.findall(r'price: (\d+), purchaseId: "(theme_\w+)", boardId: "(\w+)"', src)
    assert len(themes) == 2
    for price, theme, board in themes:
        theme_price = round(int(price) * 0.7)
        assert _canonical(theme) == theme_price, theme
        assert _canonical(board) == int(price) - theme_price, board


def test_mobile_item_prices_match_the_server():
    src = (REPO / "mobile/lib/store/catalog.ts").read_text(encoding="utf-8")
    for item_id, price in re.findall(r'id: "(\w+)",\s*label: "[^"]*",\s*description: "[^"]*",\s*pricePc: (\d+)', src):
        assert _canonical(item_id) == int(price), item_id
    banner_price = int(re.search(r'pricePc: (\d+),\s*category: "banner"', src).group(1))
    for banner in re.findall(r'banner\("(\w+)"', src):
        assert _canonical(banner) == banner_price, banner
    piece_price = int(re.search(r"PIECE_PRICE_PC = (\d+)", src).group(1))
    discounted = dict(re.findall(r"(\w+_grid): (\d+)", re.search(r"DISCOUNTED_BOARDS[^{]*\{([^}]*)\}", src).group(1)))
    default_board = int(re.search(r"DISCOUNTED_BOARDS\[boardId\] \?\? (\d+)", src).group(1))
    grids = re.findall(r'grid\("\w+", "[^"]*", "[^"]*", "(\w+)", "(\w+)"', src)
    assert len(grids) >= 13
    for board, piece in grids:
        assert _canonical(board) == int(discounted.get(board, default_board)), board
        assert _canonical(piece) == piece_price, piece
