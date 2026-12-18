"""Deprecated fields kept so old app builds keep working after PentaShards were removed.

PentaShards no longer exist. ProtoCredits is the only currency. Android builds
released before the single-currency change still read ``user.shards`` and call
``value.toLocaleString()`` on it, which throws if the field is missing. Until
those builds are gone, every user payload keeps a constant ``shards: 0``.

Everything deprecated for the shard removal lives in this one file.

REMOVE AFTER: 2027-06-30, once the single-currency Android build has been
live long enough that almost no one still runs an older build. To remove:
delete this module and its two call sites (``_serialize_user`` in
``routers/profile.py`` and ``serialize_user`` in ``routers/auth.py``).

Requests from old clients need no shim:

* ``POST /api/store/purchase-item`` ignores the old ``shard_price`` field,
  because Pydantic drops unknown fields.
* ``POST /api/store/upi-submit`` with ``currency_type: "shards"`` gets
  ``410 Gone`` (see ``SHARDS_GONE_DETAIL``).
"""
from __future__ import annotations

LEGACY_REMOVE_AFTER = "2027-06-30"

# Placeholder balance for old clients. Always 0, never read from the database.
LEGACY_USER_FIELDS: dict[str, int] = {"shards": 0}

SHARDS_GONE_DETAIL = (
    "PentaShards have been retired and can no longer be bought. "
    "Nothing was recorded for this payment. If you already paid, contact "
    "support with your UTR and we will sort it out by hand."
)


def with_legacy_user_fields(payload: dict) -> dict:
    """Return ``payload`` with the deprecated placeholder fields added."""
    return {**payload, **LEGACY_USER_FIELDS}
