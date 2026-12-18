"""ProtoCredit packs sold for real money (prices in INR).

The only payment path is the operator-verified UPI / bank-QR flow: players
scan the posted QR, pay, and submit the bank UTR through
``POST /api/store/upi-submit``. Ops then verifies the UTR against the bank
statement and credits it with ``scripts/credit_upi_payment.py``.

This table is the source of truth for what each pack costs and is worth.
The web store (``frontend/components/Storescreen.tsx``) and the mobile store
(``mobile/lib/store/catalog.ts``) show the same prices; a backend test checks
they match.
"""

PACKAGES = {
    "starter": {"credits": 100,  "bonus": 0,   "price": 49},
    "plus":    {"credits": 500,  "bonus": 50,  "price": 199},
    "pro":     {"credits": 1000, "bonus": 150, "price": 399},
    "mega":    {"credits": 2000, "bonus": 400, "price": 599},
    "elite":   {"credits": 3000, "bonus": 600, "price": 799},
}
