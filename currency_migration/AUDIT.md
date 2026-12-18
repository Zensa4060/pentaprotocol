# Single-currency migration: Phase 1 audit

| | |
|---|---|
| Spec | `PentaProtocol_Single_Currency_Spec.md`, section 3 |
| Branch | `feature/single-currency` (cut from `master` @ `48fbe89`) |
| Date | 2026-12-17 |
| Scope | Every git-tracked file except `research/` (owned by another session). No database was contacted. No code changed. |
| Method | `git grep -i` for `shard`, `pentashard`, `penta_shard`, `PentaShard`, `\bPS\b`, `ps_`, `buyps`, plus currency icon and asset names. Then I read every hit and the payment, store, mission and XP code paths end to end. |

Owner answers gathered during the audit (2026-12-17):

- **PC credit step:** done by **manual edit in MongoDB Atlas** (`$inc users.protocredits` and set the `upi_payments` row to `paid` by hand).
- **Shard packs sold for money:** **none have ever been approved or credited.**
- **"UTR concurrency" and "DM reconnect" regression tests:** **they don't exist yet.**
- **CHRONICLE mission after shards are removed:** **XP only.** Keep the 200,000 XP, drop the 10,000 shards, and fix the copy that promises a free theme.

---

## 0. Executive summary

1. **Shards barely exist on the server.** There are three ways in: the CHRONICLE mission grants 10,000, a shard pack credited by hand after a UTR (never happened, per owner), and any manual Atlas edit. There is one way out: `POST /api/store/purchase-item`. Matches pay **0** shards.
2. **No item is priced only in shards.** Five items cost PC **and** shards. Under the spec's rule each keeps its PC price only (section 3).
3. **There is no shard↔PC conversion** anywhere in code. The only relationship is indirect, through INR pack prices (section 5).
4. **Missions already pay XP on the server** (daily 250, weekly 2,500, permanent 500–10,000). The shard numbers on web mission cards are **client-side only**. They are added to a `localStorage` counter and shown as part of the balance, but the server never sees them and they can't be spent.
5. **The ProtoCredit purchase path has serious problems that predate this migration and have nothing to do with shards.** They must be known before Phase 2 touches this code (section 6):
   - The PC **"pro" pack is ₹399 on web and mobile but ₹349 on the backend**, so every pro-pack UTR submission is rejected.
   - **The web client swallows every submission error** and shows "Payment Submitted" anyway.
   - **The mobile app has no UTR submission at all.** It shows a QR code and a "Done" button.
   - The credit is a manual Atlas edit: **not atomic, no ledger entry, no idempotency marker**.
6. **The mission claim endpoint trusts the client completely.** Any `d_`/`w_`/`perm_` id is accepted with **any `periodKey`**, so XP is unlimited and **`perm_rank_legend` can be re-claimed forever for +10,000 shards and +200,000 XP each time.** Phase 2 plans to raise mission XP 3–5×, so this matters more after Phase 2. It also means shard balances need checking for abuse before any balance-to-XP conversion (section 8, query 8.6).
7. **The level-5 ranked gate can already be passed without PvP.** First wins against the three 5×5 bots pay 1,000 + 2,000 + 4,000 = **7,000 XP, exactly level 5**.
8. **Old Android builds will crash** on the Profile tab if `shards` disappears from `/api/profile/me` or auth responses, because `undefined.toLocaleString()` throws. Placeholder `shards: 0` is required (section 9).
9. **No minimum-app-version or force-update mechanism exists** in the backend or the mobile app.
10. **There is no automated test suite.** `backend/tests/` holds one smoke script and there's no pytest config. Phase 2 must build test infrastructure from scratch before it can add the payment tests the spec requires.

---

## 1. Every place shards appear

Line numbers refer to `48fbe89`. "Touches payment" marks code on the ProtoCredit purchase path (see section 6).

### 1a. Backend logic

| File:line | What it does |
|---|---|
| `backend/app/routers/store.py:34-40` | `SHARD_PACKAGES`: five real-money shard packs (₹25/99/149/299/399 for 100/550/1150/2400/3600 shards incl. bonus). |
| `backend/app/routers/store.py:43-66` | `_purchased_pack_ids_by_lane`: splits legacy `payments` rows into `protocredits` and `shards` lanes. |
| `backend/app/routers/store.py:91` | `UpiSubmitRequest.currency_type` (default `"protocredits"`, accepts `"shards"`). **Touches payment.** |
| `backend/app/routers/store.py:104-105` | `upi_submit` chooses `SHARD_PACKAGES` or `PACKAGES` by `currency_type`. **Touches payment: the PC flow shares this branch.** |
| `backend/app/routers/store.py:138` | Stores `currency_type` on the `upi_payments` row. **Touches payment.** |
| `backend/app/routers/store.py:162` | `PurchaseItemRequest.shard_price` field. |
| `backend/app/routers/store.py:165-192` | `_ITEM_PRICE_OVERRIDES` as `(pc, shards)` tuples. Shard-priced rows: `theme_space` (2099, 700), `theme_pixel` (2099, 700), `space_grid` (900, 300), `pixel_grid` (900, 300), `coin_bundle_wraith_king` (299, 50). |
| `backend/app/routers/store.py:199-206` | `_canonical_item_price` returns `(pc, shards)`. Defaults: `*_grid` (1599, 0), `piece_*` (599, 0). |
| `backend/app/routers/store.py:316-320` | Requires the client's `shard_price` to exactly equal the canonical shard price, otherwise 400 "Invalid price for item". |
| `backend/app/routers/store.py:336-337` | 400 "Insufficient PentaShards." |
| `backend/app/routers/store.py:342-348` | One `update_one` doing `$inc {protocredits: -price, shards: -shard_price}`. PC and shards are debited in the same write. |
| `backend/app/routers/store.py:365-370` | Writes a second `store_purchases` ledger row with `currency_type: "shards"`. |
| `backend/app/routers/profile.py:201-202` | `claim-mission`: `perm_rank_legend` adds `$inc {shards: 10000}`. |
| `backend/app/routers/profile.py:217-224` | Records `shards_earned` (10,000) to `economy_events`. |
| `backend/app/routers/game.py:369-375` | `award_ranked_match_result` calls `record_match_reward(..., shards=0)`. Matches pay no shards. |
| `backend/app/routers/auth.py:292` | Password signup inserts `shards: 0`. |
| `backend/app/routers/auth.py:595` | Google signup inserts `shards: 0`. |
| `backend/app/core/economy_watch.py:76-78` | `KIND_SHARDS_PAID`, `KIND_SHARDS_EARNED`, `KIND_SHARDS_SPENT`. |
| `backend/app/core/economy_watch.py:83` | `KIND_SHARDS_EARNED` in `_EARNED_KINDS` (counts toward the funnel detector). |
| `backend/app/core/economy_watch.py:99,108` | 24h ceiling for `shards_earned` = 30,000. The comment "matches pay out ~50 each" is stale. |
| `backend/app/core/economy_watch.py:21,155` | Comments mentioning shards. |
| `backend/app/core/economy_watch.py:300-329` | `record_match_reward(xp, shards)` has a `shards` parameter and branch. |
| `backend/app/routers/argus.py:18,25-30` | Imports `SHARD_PACKAGES` to price legacy rows in INR. |
| `backend/app/routers/argus.py:105` | Revenue `by_currency` includes a `shards` bucket. |
| `backend/app/routers/argus.py:174` | Virtual spending includes the `shards_spent` kind. |
| `backend/app/routers/syros.py:101` | The SYROS AI assistant's system prompt says the store sells "**Shards** and **Protocredits** cosmetics". |

### 1b. API responses and contracts

| Endpoint | Shard surface |
|---|---|
| `GET /api/profile/me` and every route returning `_serialize_user` (`profile.py:84-156`, 13 call sites: claim-mission, tutorial-state, claim-bot-defeat, claim-unranked-bot-series, claim-bot-*-reward, …) | `"shards": user.get("shards", 0)` at `profile.py:92` |
| Auth responses using `serialize_user` (`auth.py:170-195`): `/me`-style, login, register, Google, 2FA (`auth.py:244, 322, 454, 654, 807`) | `"shards"` at `auth.py:185` |
| `POST /api/store/purchase-item` | Request field `shard_price`. Error "Insufficient PentaShards." |
| `POST /api/store/upi-submit` | Request `currency_type: "shards"` accepted and routed to `SHARD_PACKAGES`. **Shared with the PC flow.** |
| `GET /api/store/purchased-packs` | Returns `{protocredits: [...], shards: [...]}`. No web or mobile caller found (dead endpoint). |
| `GET /api/argus/stats` (machine-to-machine, `X-Argus-Key`) | `revenue.paid_payments.by_currency_type.shards`, `shards_spent` categories |
| `backend/app/models/user.py:27` | `UserResponse.shards`. The model is **not used** by any route (dead). |

### 1c. Database fields and collections

| Collection.field | Notes |
|---|---|
| `users.shards` (int) | The only balance field. Set to 0 on signup; `$inc` by claim-mission and purchase-item. |
| `upi_payments.currency_type` = `"shards"` (+ `package_id` keyed into `SHARD_PACKAGES`) | Shard-pack UTR submissions. Owner says none were ever credited, but **pending rows may still exist** (query 8.4). |
| `payments.currency_type` = `"shards"` | Legacy gateway rows, read by `purchased-packs` and Argus. |
| `store_purchases` rows with `currency_type: "shards"`, `amount_spent` | Shard spend ledger (one row per shard-priced purchase). |
| `economy_events.kind` in `shards_earned`/`shards_paid`/`shards_spent` | Only `shards_earned` is actually written (CHRONICLE claims). The docstring says a 90-day TTL, but `database.py:95-110` creates **no** TTL index. Confirm with `getIndexes()` (query 8.8). |
| No dedicated shard collection | Shard history lives only in `store_purchases`, `economy_events` and `users.mission_claims` keys. |
| Browser `localStorage` `pp_mission_state_{userKey}.shardBalance` (web) | Client-only "mission shards". **Not in the DB**, so the migration can't archive or convert it. |

### 1d. Web UI (Next.js, `frontend/`)

| File:line | What it does |
|---|---|
| `components/Storescreen.tsx:12,149-151` | Imports `SHARDS_DARK_SVG`; `ShardSVG` icon component. |
| `components/Storescreen.tsx:69-72` | `SHARD_PACKAGES = PACKAGES.map(price/2)`: client shard prices ₹24/99/199/299/399, **which disagree with the backend's** ₹25/99/149/299/399. |
| `components/Storescreen.tsx:74-75` | Theme cards: `unlock: "2,999 PC + 1,000 PS"`, `shardPrice: 1000`. |
| `components/Storescreen.tsx:204-206` | `CoinBundle.shardPrice`; Wraith King coin `shardPrice: 50`. |
| `components/Storescreen.tsx:712-714,756-762` | `buyCurrencyType: "protocredits" \| "shards"` state shared by the single top-up modal; `selectedShards`; `shardBalance = user.pentashards ?? user.shards`. |
| `components/Storescreen.tsx:880-887,928-929` | Deep-link `buyps` / `buypentashards` / `shards` opens the shard top-up; pushes `/store/buyps`. |
| `components/Storescreen.tsx:962-1000` | `handleBuyCosmetic` / `proceedBuyCosmetic` check the shard balance and send `shard_price` (theme bundles split 70/30 into theme and board, giving 700 + 300). |
| `components/Storescreen.tsx:1020,1046-1049,1221-1250` | Price tags render "PC + PS". |
| `components/Storescreen.tsx:1177-1196` | "PentaShards" top-up card, balance, pack chips, "BUY PS" button. |
| `components/Storescreen.tsx:1446-1477,1495,1593-1594` | Top-up modal copy and colours switch on `buyCurrencyType === "shards"`. **Touches payment: the same modal sells PC.** |
| `components/Storescreen.tsx:1510` | Confirm dialog shows "+ N shards". |
| `components/Storescreen.tsx:1569-1574` | `upi-submit` sends `currency_type: buyCurrencyType`. **Touches payment.** |
| `components/NavBar.tsx:8,240,365-374,559-560,626,663-674` | Shard balance pill = `user.shards` + localStorage mission bonus; tooltip copy. |
| `components/ProfileScreen.tsx:9,301,425-434,780,1045-1063,1139-1145` | "Penta Shards" stat tile and hero balance (server + localStorage bonus). |
| `components/ProfileScreen.tsx:1373` | Delete-account warning "Forfeit all ProtoCredits and PentaShards". |
| `components/MissionsScreen.tsx:31,64,81` | Shard icon import and component. |
| `components/MissionsScreen.tsx:44-62` | `collectClaimableShardClaims` builds `{missionId, shards, xp}`. |
| `components/MissionsScreen.tsx:178,197` | After a successful server claim, adds `mission.shards` to the localStorage balance. |
| `components/MissionsScreen.tsx:244` | Header copy "Earn Shards & XP". |
| `components/MissionsScreen.tsx:349-377,584-648` | **"Claim all" is enabled only when `totalShards > 0`.** Removing shard values without changing this disables claim-all. |
| `components/MissionsScreen.tsx:456-457,532-533` | Mission card reward shows the shard icon and amount. |
| `components/PatchNotesScreen.tsx:43,218` | Patch-note copy. |
| `components/CollectionScreen.tsx:936` | Sends `shard_price: 0` on collection purchases. |
| `lib/currencyIcons.ts:3,5` | `SHARDS_LIGHT_SVG`, `SHARDS_DARK_SVG` (inline SVG shard icon). |
| `lib/missionsDefinitions.ts:30` | `MissionDef.shards` field (required). |
| `lib/missionsDefinitions.ts:226-253,288-366` | Per-mission shard values (full table in section 7). |
| `lib/missionsClient.ts:17,74,120,136-172` | `shardBalance` state; `claimMissionReward` / `claimAllMissionRewards` add shards locally. |
| `lib/routes.ts:33` | `STORE_BUY_PS: "/store/buyps"`. |
| `app/store/buyps/page.tsx:6-15` | Route opening the "Buy PentaShards" modal. |
| `lib/tutorialContent.ts:981,986` | Store tutorial copy ("Some items are Shards-priced…", "Shards and Protocredits are shown…"). |
| `lib/guidedGames.ts:377` | Guided-game dialogue "Shards and Protocredits. Earn them, spend them…". |

### 1e. Mobile UI (Expo, `mobile/`)

| File:line | What it does |
|---|---|
| `lib/types.ts:51` | `User.shards: number` (non-optional). |
| `app/(tabs)/profile.tsx:237` | `<CurrencyChip kind="ps" value={user.shards} variant="tile" />`. **Crashes if `shards` is undefined** (see section 9). |
| `app/(tabs)/profile.tsx:310` | `user.shards.toLocaleString()`. **Crashes if `shards` is undefined.** |
| `app/store.tsx:103-104` | Balance check `user.shards < item.pricePs`; alert "Not enough ProtoCredits or PentaShards." |
| `app/store.tsx:165,175,180,201` | `currency: "PC" \| "PS"`; header eyebrow; shard chip (`?? 0`, safe); "N PC · +N PS" price meta. |
| `app/store.tsx:327-343,362` | "PENTASHARDS" top-up section and checkout title. **Touches payment: the same modal sells PC.** |
| `components/CurrencyChip.tsx:2-38` | `kind: "pc" \| "ps"`, `penta-shards.png`, PS colour. `value.toLocaleString()` at lines 46/56 throws on `undefined`. |
| `lib/store/catalog.ts:10,29-30,37-38,47-48,80-81` | `pricePs` on items. Shard-priced: themes 700, Wraith King coin 50. |
| `lib/store/catalog.ts:158-161` | `PS_PACKAGES = PC_PACKAGES.map(priceInr/2)` (₹24/99/199/299/399, same drift as web). |
| `lib/store/api.ts:5-14` | `purchaseStoreItem(..., shardPrice)` sends `shard_price`. |
| `lib/store/api.ts:32-44` | `submitUpiPayment(..., "protocredits" \| "shards")`. **Never called** (no UTR input on mobile). |
| `lib/missions.ts:14,39,60` | Comments and `perm_rank_legend` reward label "XP + Shards". |
| `lib/hooks/useProfileSync.ts:12` | Comment mentioning shards. |

### 1f. Admin

- **There is no admin UI in this repo**, and **no backend endpoint credits or debits PC or shards.** `backend/app/routers/admin.py` covers only moderation: flagged users, review, events, clear-flag, ban/unban, role, void match. It has **zero** shard or currency references.
- The "admin tooling" for currency is the owner's manual Atlas edits. Removing shard tools therefore means updating the ops procedure (`docs/OPS.md` section 7), not code.
- `backend/app/routers/argus.py` is the only stats surface with shard numbers (see 1a/1b).

### 1g. Copy and legal

| File:line | Text |
|---|---|
| `frontend/app/terms/page.tsx:68` | Features list "virtual goods store (ProtoCredits, PentaShards, …)" |
| `frontend/app/terms/page.tsx:82` | "PentaShards (PS) may be purchased or earned through gameplay." |
| `frontend/app/terms/page.tsx:150` | "unused ProtoCredits and PentaShards are forfeited" |
| `frontend/app/privacy/page.tsx:64` | "balances of ProtoCredits (PC) and PentaShards (PS)…" |
| `frontend/app/refund/page.tsx:46,70` | "virtual currency (ProtoCredits and PentaShards)…", "ProtoCredits or PentaShards that have been used…" |
| `mobile/app/legal/[doc].tsx:40,52,80,105` | Mobile copies of the Terms and Privacy text above |
| `frontend/components/PatchNotesScreen.tsx:43,218`, `mobile/app/patchnotes.tsx:50,120` | Patch notes |
| `backend/app/routers/syros.py:101` | AI assistant system prompt |
| `docs/OPS.md:295` | "records every XP / shard / protocredit delta" |
| Emails | None. `backend/app/services/otp_service.py` has no currency text. |
| Play Store listing | **None in repo** (no fastlane or metadata folder). It has to be edited by hand in Play Console. |

Changing Terms or Privacy text normally means bumping `CURRENT_LEGAL_VERSION` (`backend/app/routers/auth.py:54`, mirrored at `frontend/lib/legalAcceptance.ts:6`). That re-gates `purchase-item` and `upi-submit` behind re-acceptance. See risk R14.

### 1h. Assets and icons

| Asset | Used by | Shard? |
|---|---|---|
| `mobile/assets/images/penta-shards.png` | `CurrencyChip.tsx:18` | **Yes. Remove in Phase 2.** |
| `frontend/lib/currencyIcons.ts` `SHARDS_LIGHT_SVG` / `SHARDS_DARK_SVG` | NavBar, ProfileScreen, MissionsScreen, Storescreen | **Yes (inline SVG).** |
| `frontend/public/penta-coin.png`, `mobile/assets/images/penta-coin.png` | Rulebreaker **coin toss** "PENTA" face (`GamePieces.tsx:374`, `RulebreakerFlow.tsx:544`, `RulebreakerOverlay.tsx:42`) | **No. Keep.** |
| `proto-coin.png`, `proto-credits.png` | Coin toss / PC chip | No |

### 1i. Tests

- **No shard tests exist, and no test suite exists at all.** `backend/tests/smoke_analyze.py` is a single smoke script unrelated to currency. `backend/test_results*.txt` are stale outputs. Owner confirmed the UTR-concurrency and DM-reconnect regression tests were never written.

### 1j. False positives: do NOT rename or remove

These match "shard" or "PS" but are **not the currency**:

- **Cosmetic item IDs stored in `users.purchased_items`:** `piece_snowflake_shard`, `piece_glacier_shard` (`store.py:243-244`, `catalog.ts:106-107`, `CollectionScreen.tsx:202-203,268-279`). Renaming them would break ownership.
- Piece-skin keys `snowflake_shard` / `glacier_shard` and components `IceShardPiece`, `IceShard`, `useSnowflakeShard`, `isSnowShard`, `isGlacierShard` (`GamePieces.tsx`, `GameScreen.tsx`, `GlacierGrid.tsx`, `MatchSidebar.tsx`, `Storescreen.tsx:422-433`, `customTheme.ts:12`, `mobile/components/game/*`, `mobile/lib/cosmetics/boardSkin.ts`).
- "Ice shards" visual effects in `GlacierGrid.tsx` and `mobile/components/game/skins/webCanvas.ts`.
- Bot name `"SHARDUL"` (`frontend/lib/unrankedBots.ts:32`, `mobile/lib/unrankedBots.ts:15`).
- `const ps = PIECE_SKIN_DATA[...]` (`frontend/lib/customTheme.ts:123-124`).
- Binary "PS" hits inside `backend/rust_engine/target/**`, fonts, audio and images.
- **Generated bundles** `mobile/bundle.js`, `mobile/b2.js`, `mobile/b4.js`, root `b3.js` (~12 MB each, tracked). They contain compiled shard strings. Delete or regenerate them; don't edit by hand (risk R16).

---

## 2. How shards are earned

| Source | Where | Amount | Status |
|---|---|---|---|
| CHRONICLE mission claim (`perm_rank_legend`) | `profile.py:201-202` | +10,000 per claim | **Live and repeatable through any `periodKey` (exploit, R1).** |
| Real-money shard pack via UTR, credited by hand | `store.py:34-40,104-105` + manual Atlas edit | 100–3,600 | Sellable in UI; owner says **none ever credited**. |
| Manual Atlas edit or admin grant | (outside code) | any | Possible; unlogged. |
| Matches (ranked/unranked/bots) | `game.py:373` | **0** | `shards=0` hard-coded. |
| Level-ups, daily login, conversions | - | - | **None exist.** |
| Web mission "shards" | `missionsClient.ts:136-172` | 10–10,000 per mission | **Client-only localStorage counter.** Never sent to the server and can't be spent (the server checks `users.shards`). |
| Signup | `auth.py:292,595` | 0 | - |

## 3. How shards are spent

The only spend path is `POST /api/store/purchase-item` (`store.py:308-372`). The item must be in today's rotation. One `$inc` debits PC and shards together.

| Item id | PC | Shards | Priced in | Sold where |
|---|---|---|---|---|
| `theme_space` | 2,099 | 700 | **both** | Web theme bundle, mobile theme |
| `theme_pixel` | 2,099 | 700 | **both** | Web theme bundle, mobile theme |
| `space_grid` | 900 | 300 | **both** | Web theme bundle (board half) |
| `pixel_grid` | 900 | 300 | **both** | Web theme bundle (board half) |
| `coin_bundle_wraith_king` | 299 | 50 | **both** | Web + mobile coin |
| 20 banners (`digital_rain` … `lava_lamp`) | 499 | 0 | PC only | |
| Other `*_grid` boards | 1,599 | 0 | PC only | |
| `piece_*` | 599 | 0 | PC only | |

- **No item is priced only in shards**, so the spec's re-price-or-hide rule has nothing to hide.
- Under the spec's rule, the five "both" items keep their PC price only, so each gets cheaper by its shard part. The web label "2,999 PC + 1,000 PS" becomes "2,999 PC". Flagged for a pricing decision in R21.
- Free bot-reward claims (`/api/profile/claim-*`) never involve shards.

## 4. Can shards be bought with real money?

**Yes. The store sells them, but the owner has never credited one.**

- Backend packs (`store.py:34-40`): starter 100 = ₹25, plus 500+50 = ₹99, pro 1000+150 = ₹149, mega 2000+400 = ₹299, elite 3000+600 = ₹399.
- Client packs (web `Storescreen.tsx:69-72`, mobile `catalog.ts:158-161`) are computed as `floor(PC price / 2)`: ₹24 / 99 / 199 / 299 / 399. **Starter (₹24 vs ₹25) and pro (₹199 vs ₹149) disagree with the backend**, so those two submissions are rejected server-side (and the web hides the rejection).
- Flow: web `/store/buyps` modal, then `POST /api/store/upi-submit {currency_type: "shards"}`, then an `upi_payments` row (`status: "pending"`, `currency_type: "shards"`), then manual credit. Mobile shows the shard QR but submits nothing.
- Records to check: `upi_payments` and legacy `payments` with `currency_type: "shards"` (queries 8.4/8.5). Spec 8.6 applies: **do not auto-process any of them**. List them and handle each one by hand.

## 5. Shard↔PC conversion

**None in code.** No endpoint, rate or function converts one to the other.

The only relationship is the INR pack prices (backend tables): 100 PS = ₹25 vs 100 PC = ₹49, so about **1 PS ≈ 0.5 PC** at starter-pack prices (0.43–0.53 across packs once bonuses are counted). That's a price ratio, not a conversion. Because no item is shard-only, the spec's "re-price with the conversion rate" rule never fires.

---

## 6. ProtoCredit payment flow, end to end

### 6a. Web

| # | Step | Code | Shard touchpoint |
|---|---|---|---|
| 1 | Open Buy-PC modal (`/store/buypc`) | `Storescreen.tsx:928-929` `openBuyModal("protocredits")` | ⚠ Same modal and state as Buy-PS (`buyCurrencyType`, `Storescreen.tsx:712`) |
| 2 | Pick pack | Client `PACKAGES` `Storescreen.tsx:62-68` (starter ₹49, plus ₹199, **pro ₹399**, mega ₹599, elite ₹799) | ⚠ `activePackages` switches on `buyCurrencyType` (`:756-757`) |
| 3 | Show QR and UPI handle | `Storescreen.tsx:~1530-1548` (QR `frontend/public/creator-payment-qr.png`, personal UPI handle hard-coded at `:1547`) | |
| 4 | User pays in their UPI app | (outside app) | |
| 5 | Enter UTR, "I HAVE PAID — SUBMIT" | `Storescreen.tsx:1565-1574` sends `POST /api/store/upi-submit {utr, amount: pkg.price, package_id, currency_type: buyCurrencyType}` | ⚠ `currency_type` from shared state |
| 6 | **Client ignores the result** | `:1575-1576` `catch {}` then `setUpiStep("success")` | **Any 400/403/500 or network failure still shows "Payment Submitted".** |
| 7 | Auth gate | `require_legal_accepted` (`auth.py:204`) returns 403 `legal_required` if the policy version is outdated | |
| 8 | Validate package | `store.py:104-108` | ⚠ `SHARD_PACKAGES if currency_type == "shards" else PACKAGES`. **This is the shard branch inside the PC path.** |
| 9 | Amount check (±₹0.5) | `store.py:114-127`. Backend `PACKAGES` (`store.py:27-33`) has **pro = ₹349**, so the web's ₹399 is rejected with `payment.fail` audit `amount_mismatch` | |
| 10 | Duplicate-UTR check | `store.py:129-131` `find_one`, then `insert_one` (`:133-141`). The race guard is the **unique index `upi_payments.utr`** (`database.py:78-80`). The `DuplicateKeyError` isn't caught, so a race returns **500** instead of 400. | |
| 11 | Pending row written | `upi_payments {user_id, utr, amount, package_id, currency_type, status: "pending", created_at}` | ⚠ `currency_type` stored for the operator to read |
| 12 | Audit | `security_audit.log_event(payment.start)` (`store.py:143-152`) | |
| 13 | Ops reconciliation | `docs/OPS.md` section 7: export bank log, match UTR | |
| 14 | **Credit (manual Atlas edit)** | Owner `$inc users.protocredits` by `credits + bonus` and sets `upi_payments.status = "paid"` | ⚠ Operator reads `currency_type` to pick the field (`protocredits` vs `shards`) and the table (`PACKAGES` vs `SHARD_PACKAGES`) |
| 15 | Balance shown | Next `GET /api/profile/me` (`profile.py:272-286`) returns `protocredits` | ⚠ Same serializer also returns `shards` |
| 16 | Spend | `POST /api/store/purchase-item` (`store.py:308-372`) | ⚠ `$inc {protocredits, shards}` in one write; shard balance check at `:336` |

### 6b. Mobile

Store → TOP-UP tab → `PC_PACKAGES` (`catalog.ts:150-156`, **pro ₹399**) or `PS_PACKAGES` → checkout modal (`store.tsx:357-392`). The modal shows "PAYMENT GATEWAY COMING SOON — Razorpay…", the QR (`mobile/assets/images/creator-payment-qr.png`) and a **"Done" button. There is no UTR field.** `submitUpiPayment` (`lib/store/api.ts:32-44`) is never called, so **mobile purchases leave no `upi_payments` row at all.** The owner has to match them to an account some other way, or the money is orphaned.

### 6c. Gateway code

None. Earlier gateway code (Razorpay) was removed. What's left: the legacy `payments` collection with unique partial indexes on `payment_id` / `order_id` (`database.py:56-75`), read by `purchased-packs` (dead) and by Argus revenue. **Manual Atlas credits don't write to `payments`**, so Argus revenue undercounts.

### 6d. Is the credit atomic and idempotent today?

| Property | Today |
|---|---|
| Unique key on the payment reference | **Yes for submission:** unique index on `upi_payments.utr`. The same UTR can't be submitted twice, by anyone. |
| Idempotent credit | **No.** Nothing in code credits. A double credit is prevented only by the operator checking `status` before editing. There's no `credited_at` / `credited_amount` / `credited_by` marker. |
| Atomic credit + ledger | **No.** Two separate manual writes (user `$inc`, then `upi_payments` status). No ledger entry is written (`economy_events.protocredits_paid` exists as a kind but nothing records it; nothing goes to `payments`). |
| Failure handling | A failed or forgotten credit leaves the row `pending`, so it stays visible. A half-done manual edit (credited but not flipped, or the reverse) is invisible. |
| Spend atomicity | **No.** `purchase_item` checks the balance, then runs an unconditional `$inc` (`store.py:334-348`). Two parallel purchases can push `protocredits`/`shards` negative, and the same item bought twice in parallel is charged twice (`$addToSet` blocks only the duplicate item). The `store_purchases` ledger row is a separate, later write. |

**What this means for Phase 2.** Spec section 8 (atomic credit + ledger, unique key, a test for "failure in the middle of crediting") assumes a credit function exists. **None does.** Phase 2 needs a decision at review: either

- (a) add an admin endpoint that does the credit in one MongoDB transaction: `upi_payments` `pending→paid` conditional update + `$inc protocredits` + ledger insert. Atlas runs a replica set, which transactions require. Or
- (b) keep crediting by hand, limit Phase 2 to removing the shard branches (steps 8, 11, 14, 16), and write a safe manual procedure plus a script.

---

## 7. Current XP system

### 7a. Level curve

`game.py:11-30`: XP to go from level L to L+1 is **1000 + 500·(L−1)**. **Max level 1000**; XP resets to 0 at the cap. `users.xp` is XP *within* the current level.

| Level | XP for this level | Total XP to reach | | Level | XP for this level | Total XP to reach |
|---|---|---|---|---|---|---|
| 1 | 1,000 | 0 | | 11 | 6,000 | 32,500 |
| 2 | 1,500 | 1,000 | | 12 | 6,500 | 38,500 |
| 3 | 2,000 | 2,500 | | 13 | 7,000 | 45,000 |
| 4 | 2,500 | 4,500 | | 14 | 7,500 | 52,000 |
| **5** | 3,000 | **7,000** | | 15 | 8,000 | 59,500 |
| 6 | 3,500 | 10,000 | | 16 | 8,500 | 67,500 |
| 7 | 4,000 | 13,500 | | 17 | 9,000 | 76,000 |
| 8 | 4,500 | 17,500 | | 18 | 9,500 | 85,000 |
| 9 | 5,000 | 22,000 | | 19 | 10,000 | 94,500 |
| **10** | 5,500 | **27,000** | | **20** | 10,500 | **104,500** |

Milestones: L25 162,000 · L30 232,000 · L50 637,000 · L100 2,524,500 · L200 10,049,500 · L500 62,624,500 · **L1000 250,249,500**.

General formula: `total(N) = 1000·(N−1) + 250·(N−1)·(N−2)`.

### 7b. XP per match

**PvP series (ranked, unranked, custom):** `award_ranked_match_result`, `game.py:272-377`. It runs once per series, guarded by `rooms.series_awarded` (`room.py:1001-1008`). A series is first to 3 game wins, or the points leader after 9 games; a tie at 9 goes to Protocolbreaker (`room.py:479-503`).

| Component | Win | Draw | Loss |
|---|---|---|---|
| Series base | 150 | 100 | 50 |
| Per game played in the series | +75 game won | +50 game drawn | +25 game lost |

| Outcome | XP |
|---|---|
| Ranked/unranked win 3–0 / 3–1 / 3–2 | **375 / 400 / 425** (up to 675 with 6 drawn games) |
| Loss 0–3 / 1–3 / 2–3 | 125 / 200 / 275 |
| **Forfeit / surrender / disconnect / quit** (`room.py:168-190, 2810-2825, 3900-3945`) | Same formula over the games played so far: quitter gets the loss result, opponent gets the win. A forfeit at 0–0 gives the winner 150 and the quitter 50. Ranked quits also call `apply_ranked_quit_penalty` and break the clean streak. |

Ranked and unranked pay **identical XP**; only ranked changes ELO (K=100 for the first 5 placement matches, then 32).

**Other XP sources:**

| Source | Where | XP |
|---|---|---|
| Legacy per-game award | `award_game_result` `game.py:155-269`, called from `game.py:542` and from `room.py:723` (5×5→7×7 upgrade in non-triple-leg rooms) | win 1,000 / draw 500 / loss 250 per game |
| Unranked bot series | `profile.py:873-1105` | Same formula as PvP from **client-reported** rounds, plus a 100,000 one-time SYROS first-defeat bonus |
| Bot first-defeat bonus, one time each | `profile.py:696-760`, `bot_rewards.py` | baltazar 1,000 · salazar 2,000 · jr 4,000 · valdorin 5,000 · eldorin 8,000 · him 10,000 · seraphina 6,000 · regina 10,000 · her 15,000 (61,000 total) |

**W (one ranked win) is 375–675, typically 400–425.** I suggest **W = 400** (a 3–1 win) for the spec section 6 ranges: daily 800–1,200, weekly 3,200–4,800. Confirm at review.

### 7c. Mission rewards today

Server: `backend/app/core/mission_xp.py`, mirrored in `frontend/lib/missionsDefinitions.ts:124-143`.

- `d_*` = **250 XP**, `w_*` = **2,500 XP**.
- `perm_*` = **500 + (FNV-1a(id) mod 9,501)**: effectively a random 500–10,000 per id, unrelated to difficulty.
- `perm_rank_legend` = **200,000 XP** (+10,000 shards).
- The server accepts **any** id with those prefixes. It doesn't check a list, completion, or the `periodKey` format.

**Web daily pool** (15 missions, 4 shown per day, rotated per browser). Every one shows **10 shards** and pays **250 XP**:

`d_ranked_wins_2`, `d_rulebreaker_wins_1`, `d_hardbot_wins_1`, `d_total_wins_3`, `d_unranked_wins_2`, `d_total_wins_5`, `d_ranked_wins_3`, `d_ranked_rulebreaker_wins_2`, `d_bot_wins_2`, `d_higher_elo_wins_1`, `d_streak_ranked_2`, `d_total_matches_3`, `d_total_wins_2`, `d_rulebreaker_wins_2`, `d_ranked_wins_4`.

**Web weekly pool** (8 missions, 4 shown per week). Every one pays **2,500 XP**:

| Mission | Shards shown | | Mission | Shards shown |
|---|---|---|---|---|
| `w_ranked_wins_15` | 100 | | `w_ranked_wins_12` | 90 |
| `w_higher_elo_wins_2` | 75 | | `w_total_matches_25` | 70 |
| `w_total_wins_10` | 60 | | `w_streak_ranked_5` | 85 |
| `w_rulebreaker_wins_5` | 80 | | `w_rulebreaker_ranked_4` | 95 |

**Web permanent missions** (56). Format: mission → shards shown / server XP.

| Group | Mission → shards / XP |
|---|---|
| Level | `perm_level_5` 15/2,740 · `_10` 15/9,617 · `_15` 15/3,882 · `_20` 15/3,718 · `_25` 15/9,453 · `_30` 15/3,062 · `_40` 15/5,364 · `_50` 15/7,666 · `_60` 15/9,968 · `_75` 19/1,335 · `_90` 22/7,560 · `_100` 25/8,401 · `_125` 31/4,312 · `_150` 38/791 · `_180` 45/6,344 · `_200` 50/6,306 · `_250` 62/6,657 · `_300` 75/1,116 · `_350` 88/4,122 · `_400` 100/4,649 · `_450` 112/1,643 · `_500` 125/9,124 · `_600` 150/3,156 · `_700` 175/5,225 · `_800` 200/3,158 · `_900` 225/3,569 · `_1000` 250/6,128 |
| Rank | `perm_rank_advanced` 200/9,129 · `_professional` 200/5,784 · `_emerald` 220/1,369 · `_master` 240/1,314 · **`perm_rank_legend` 10,000/200,000** (server also credits 10,000 real shards) |
| Streak | `perm_ranked_winstreak_10` 320/8,158 |
| Ranked wins | `perm_ranked_wins_10` 20/3,767 · `_25` 45/930 · `_50` 90/1,816 · `_75` 135/4,930 · `_100` 180/4,556 · `_150` 260/9,208 · `_200` 260/9,746 · `_300` 260/6,213 · `_400` 260/3,612 · `_500` 260/3,037 |
| Total wins | `perm_total_wins_20` 28/7,501 · `_40` 56/4,954 · `_60` 84/2,008 · `_80` 112/761 · `_100` 140/2,763 · `_150` 210/6,711 · `_200` 240/887 |
| Ranked played | `perm_ranked_play_25` 28/7,012 · `_50` 55/2,843 · `_100` 110/7,000 · `_150` 165/505 · `_200` 220/1,032 · `_300` 220/5,507 |
| **Total** | **16,545 shards shown / 462,119 XP** |

Only the CHRONICLE shards are real. Every other shard number above lives only in the browser.

**Mobile missions** (`mobile/lib/missions.ts`). Labels are XP-only except CHRONICLE:

- Daily (4 fixed): `d_total_wins_2`, `d_total_wins_3`, `d_total_matches_3`, `d_total_wins_5`. 250 XP each.
- Weekly (4 fixed): `w_total_wins_10`, `w_total_matches_25`, `w_total_wins_15`\*, `w_total_matches_15`\*. 2,500 XP each. Two of them advertise **"+50 ProtoCredits" that is never credited** (R10).
- Permanent (7): `perm_total_wins_10`\* 9,207 · `perm_total_wins_50`\* 7,256 · `perm_total_wins_100` 2,763 · `perm_level_5` 2,740 · `perm_level_25` 9,453 · `perm_rank_master` 1,314 · `perm_rank_legend` 200,000 ("XP + Shards").

\* Mobile-only ids. The server accepts them because of the prefix rule.

### 7d. Level unlocks

| Level | Unlock | Where |
|---|---|---|
| **5** | **Ranked**: queue, create, join | Backend `room.py:2273` (queue), `:2550` (create), `:2676` (join). Web `LobbyScreen.tsx:102`, `multiplayerscreen.tsx:65,226,259,276`. Mobile `multiplayer/index.tsx:176,188-190` |
| 20 / 30 / 50 / 100 / 300 | Titles Protocol / Apex / Architect / Ascendant / Transcendent | `frontend/components/ProfileScreen.tsx:93-181`, `mobile/lib/collection/titles.ts:24-41` |

Other progression isn't level-gated. Ranks come from ELO; 6×6 and 7×7 bot boards unlock by defeating JR and HIM.

### 7e. Gate check and level times today (baseline before Phase 2)

- **Bots alone:** a brand-new account reaches **level 5 in minutes, with no PvP.** baltazar + salazar + jr first defeats = 7,000 XP.
- **Missions:** claimable without completion (R1), so there's effectively no gate. An honest day-1 player gets about 4×250 (dailies) plus any weeklies finished on day 1 (up to 4×2,500).
- **Rough "normal play" baseline** (my assumptions, to be replaced by a proper model in Phase 2): 6 PvP series a day at 50% wins (400 per win, 200 per loss, so 1,800 XP/day), 3 of 4 dailies (750/day), and 2 weeklies a week (≈714/day). Bot bonuses and one-time permanent missions excluded.

| Reach | Matches only (1,800/day) | Matches + daily/weekly missions (3,264/day) |
|---|---|---|
| Level 5 (7,000) | 3.9 days | 2.1 days |
| Level 10 (27,000) | 15 days | 8.3 days |
| Level 20 (104,500) | 58 days | 32 days |

One-time permanent missions reached along the way (e.g. `perm_level_5` 2,740, `perm_level_10` 9,617, `perm_total_wins_20` 7,501) shorten these noticeably. The Phase 2 report should model them.

---

## 8. Data numbers: queries to run

I didn't connect to any database (production was off-limits; the old Atlas cluster is deleted, and no local or staging copy exists in the repo). Run these in `mongosh` against the restored or current DB, **read-only**:

```js
// 8.1  Users with a shard balance > 0
db.users.countDocuments({ shards: { $gt: 0 } })

// 8.2  Total shards in circulation (+ holders, negatives, missing/odd types)
db.users.aggregate([{ $group: {
  _id: null,
  total:    { $sum: "$shards" },
  holders:  { $sum: { $cond: [{ $gt: ["$shards", 0] }, 1, 0] } },
  negative: { $sum: { $cond: [{ $lt: ["$shards", 0] }, 1, 0] } },
  users:    { $sum: 1 } } }])
db.users.countDocuments({ shards: { $exists: false } })
db.users.countDocuments({ shards: { $exists: true, $not: { $type: ["int", "long", "double"] } } })

// 8.3  Largest balances (top 20) + distribution
db.users.find({ shards: { $gt: 0 } }, { username: 1, shards: 1, level: 1, xp: 1, elo: 1, created_at: 1 })
        .sort({ shards: -1 }).limit(20)
db.users.aggregate([{ $match: { shards: { $gt: 0 } } },
  { $bucket: { groupBy: "$shards", boundaries: [1, 100, 1000, 10000, 10001, 100000, 1e15],
               default: "other", output: { users: { $sum: 1 }, total: { $sum: "$shards" } } } }])

// 8.4  Pending / any purchases linked to shards (spec 8.6: list, never auto-process)
db.upi_payments.find({ currency_type: "shards" }).sort({ created_at: 1 })
db.upi_payments.aggregate([{ $group: { _id: { currency: "$currency_type", status: "$status" },
  n: { $sum: 1 }, inr: { $sum: "$amount" } } }])

// 8.5  Legacy gateway rows linked to shards
db.payments.find({ currency_type: "shards" })

// 8.6  CHRONICLE claims per user: each claim = +10,000 shards. >1 per user = exploit (R1)
db.users.aggregate([
  { $project: { username: 1, shards: 1, elo: 1,
      c: { $objectToArray: { $ifNull: ["$mission_claims", {}] } } } },
  { $unwind: "$c" },
  { $match: { "c.k": /:perm_rank_legend$/ } },
  { $group: { _id: "$_id", username: { $first: "$username" }, elo: { $first: "$elo" },
      shards: { $first: "$shards" }, claims: { $sum: 1 }, keys: { $push: "$c.k" } } },
  { $sort: { claims: -1 } }])

// 8.7  Shard earn / spend history that the archive must capture
db.economy_events.aggregate([{ $match: { kind: { $in: ["shards_earned", "shards_paid", "shards_spent"] } } },
  { $group: { _id: { kind: "$kind", source: "$source" }, n: { $sum: 1 }, total: { $sum: "$amount" },
      first: { $min: "$at" }, last: { $max: "$at" } } }])
db.store_purchases.aggregate([{ $match: { currency_type: "shards" } },
  { $group: { _id: "$item_id", n: { $sum: 1 }, spent: { $sum: "$amount_spent" } } }])

// 8.8  Is economy_events TTL'd? (docstring says 90 days, code creates no TTL)
db.economy_events.getIndexes()

// 8.9  Payment-safety context (not shard-specific, needed for spec section 8)
db.upi_payments.find({ status: "pending" }).sort({ created_at: 1 })            // must survive migration
db.upi_payments.find({ currency_type: "protocredits", package_id: "pro" })     // pro-pack rejections leave NO row; see R5
db.users.countDocuments({ protocredits: { $lt: 0 } })                          // purchase race victims (R6)
db.upi_payments.getIndexes()                                                   // confirm utr_1 is unique

// 8.10 Mission-claim abuse beyond CHRONICLE: non-standard period keys
db.users.aggregate([
  { $project: { username: 1, c: { $objectToArray: { $ifNull: ["$mission_claims", {}] } } } },
  { $unwind: "$c" },
  { $match: { "c.k": { $not: /^(daily:\d{4}-\d{2}-\d{2}|weekly:\d{4}-\d{2}-\d{2}|permanent:all_time):/ } } },
  { $group: { _id: "$_id", username: { $first: "$username" }, odd: { $sum: 1 }, sample: { $push: "$c.k" } } },
  { $sort: { odd: -1 } }, { $limit: 50 }])
```

What to expect: since no shard packs were ever credited, every legitimate shard balance should be a multiple of 10,000 (CHRONICLE) minus what was spent on the five items in section 3. Balances that don't fit that pattern came from a manual edit or from abuse.

Query 8.10 assumes the web date format. Check one mobile period key first and widen the regex if mobile uses another format.

---

## 9. Risks the spec doesn't cover

### Old clients and versioning

**R3. No force-update path.**
- There's no `min_app_version`, version header or force-update check anywhere in the backend or the mobile app.
- `expo-updates` isn't installed. `app.json` has `version: "1.0.0"`, and `eas.json` uses `appVersionSource: "remote"`.
- Per spec 7.3 I didn't build one. **The compatibility fields have to stay until enough users have updated on their own.**

**R4a. What old mobile builds break on if shard fields go away:**
- `/api/profile/me` and the auth responses without `shards`: `setProfile` replaces the cached user wholesale (`mobile/lib/store.ts:167-170`). The Profile tab then throws `TypeError` at `CurrencyChip.tsx:46` (`value.toLocaleString()`, via `profile.tsx:237`) and at `profile.tsx:310`. **This is a crash. Keep `shards: 0` in both serializers** (`profile.py:92`, `auth.py:185`).
- The store header already uses `?? 0` (`store.tsx:180`), so it's safe.
- `store.tsx:103` compares `undefined < n`, which is `false`, so the purchase proceeds to the server.
- Old builds send `shard_price: 700` (themes) and `50` (Wraith King). If Phase 2 sets those canonical shard prices to 0, the exact-match check (`store.py:319`) returns 400 "Invalid price for item". That's not a crash (an alert shows), but **old clients can't buy those items**. Decide whether to accept and ignore a legacy `shard_price` during the transition.
- The old mobile PS top-up tab will keep showing shard packs and the QR. People can still pay real money for a pack that no longer exists. Ops needs a written rule for that.

**R4b. Shared `upi-submit`.** Spec 7.4 says to return 410 for shard-only endpoints, but `upi-submit` is shared. It must reject `currency_type: "shards"` with a clear 4xx while PC keeps working. It should also reject unknown `currency_type` values. Today any value other than `"shards"` is validated against the PC table and stored verbatim.

### Payment flow (none of these are caused by shards; all of them sit where Phase 2 will work)

**R5. ProtoCredit purchases are broken or unsafe today:**
- **(a)** PC pro pack: ₹399 on web (`Storescreen.tsx:65`) and mobile (`catalog.ts:153`) vs ₹349 on the backend (`store.py:30`). Every web pro-pack submission is rejected.
- **(b)** The web swallows submission errors and shows success (`Storescreen.tsx:1575-1576`). Combined with (a), people paid ₹399 and no row exists. Their only trace is the bank statement and the `payment.fail amount_mismatch` audit events (`db.security_events.find({event_type: "payment.fail", "meta.reason": "amount_mismatch"})`).
- **(c)** Mobile has no UTR submission.
- **(d)** A duplicate-UTR race returns 500, not 400.
- **(e)** The credit is manual, not atomic, and leaves no ledger entry (section 6d).
- **(f)** Mobile banners are priced 299 vs backend 499 (`catalog.ts:47` vs `store.py:167-186`), so every mobile banner purchase fails.
- **(g)** Mobile Space and Pixel grid bundles buy the board at 1599/0, but the backend expects 900/300 (`api.ts:21` vs `store.py:189-190`), so they fail.
- **(h)** Pack and price tables are copied in three places (backend, web, mobile) and have drifted apart.

Recommendation: fix (a), (b) and (d) in Phase 2 alongside the shard removal, since the spec requires PC purchases to keep working. Treat (c) and (e) as decisions (see section 6d).

**R6. Purchase race.** `purchase_item` debits with an unconditional `$inc` after a stale balance read (`store.py:334-348`), which can go negative or double-charge. Phase 2 rewrites this exact update anyway. Make it conditional (`{protocredits: {$gte: price}, purchased_items: {$ne: item}}`) and check `modified_count`.

### Economy and abuse

**R1. Mission claims are unauthenticated against progress** (`profile.py:166-232`):
- The server never checks completion.
- The `periodKey` is free text, so `daily:anything1:d_x`, `daily:anything2:d_x`, … each pays again.
- Any `d_`/`w_`/`perm_` id is valid.
- **Effects:** unlimited XP (ranked gate bypass) and unlimited real shards through `perm_rank_legend`.
- **Before converting balances to XP (spec section 5), run query 8.6**, or the migration converts abused shards into levels.
- Phase 2 raises mission XP 3–5×, so fix this first: a server-side mission list, `periodKey` checked against the current server period, and completion checked against `match_history`.

**R2. The ranked gate is already soft.** Bot first-defeat XP gives exactly level 5, and unranked-bot series XP is self-reported by the client (`profile.py:873-905`). The spec's "ranked must still need real games" check fails before Phase 2 changes anything. Decide whether the gate check should count bot XP, or whether bot XP should change.

**R7. Lost-update XP race.** Every XP award (match, mission, bot) reads `level`/`xp`, computes, then does `$set` (`game.py:179-209,318-367`, `profile.py:196-204`). A concurrent mission claim and match result can overwrite each other. Larger mission XP makes the losses bigger.

**R9. Web localStorage "mission shards" disappear.** NavBar and Profile show `server shards + localStorage shardBalance`. Players may believe they hold thousands of shards they could never spend. The migration can't see these. Expect "my shards vanished" reports and say something about it in the patch notes.

**R10. The mobile "+50 ProtoCredits" beta offer** on two weekly missions (`missions.ts:10-16,73-76`) has never been credited. Once PC is the only currency this promise matters more. Decide: honour it, or remove the label.

**R11. CHRONICLE copy promises a "free theme of choice"** (`missionsDefinitions.ts:310-316`, both patch notes), and no theme grant exists. Owner decided: **XP only**. Remove the 10,000 shards and the theme copy.

**R21. "Both"-priced items get cheaper.** Keeping only the PC price (spec section 4) cuts the effective price of the two themes, the space/pixel boards and the Wraith King coin. Confirm, or set new PC prices.

### Data, legal and ops

**R8. Account deletion hard-deletes payment records** (`auth.py:1014-1015`: `payments`, `upi_payments`). That removes financial records needed for disputes and tax, and it would conflict with a reversible `archived_pentashards`. Decide whether the archive is purged on account deletion (privacy) or kept (records).

**R12. Shard history may already be gone.** If `economy_events` has a TTL index in the live DB (query 8.8), anything older than 90 days has expired. The archive can only capture what's left, plus `store_purchases`.

**R13. Leaked Atlas credentials.** `backend/server_log.txt:38` is tracked in git (UTF-16 file, added in `dd17837`). It contains the Atlas DB **username and the first characters of the password**. The cluster is deleted, but:
- delete or rotate that DB user if it was reused anywhere,
- remove the file and add it to `.gitignore`,
- purge it from history (`git filter-repo`), because the repo is on GitHub.

I haven't copied the value anywhere.

**R14. Legal version bump.** Updating Terms and Privacy normally bumps `CURRENT_LEGAL_VERSION` (`auth.py:54`) and `LEGAL_VERSION` (`frontend/lib/legalAcceptance.ts:6`). After a bump, `require_legal_accepted` returns 403 on `purchase-item` and `upi-submit` until the user re-accepts. Check that old mobile builds handle that 403 (`legal-gate.tsx`) before bumping, or the PC flow breaks for them.

**R15. No test infrastructure.** Phase 2 has to add pytest, pytest-asyncio and a Mongo test backend before writing the spec section 8 tests. A local `mongod` started as a single-node replica set is needed for transaction tests, since mongomock doesn't support transactions. "Existing regression tests must stay green" has nothing to check against yet.

**R16. Tracked build artifacts.** About 48 MB of generated JS bundles (`mobile/bundle.js`, `mobile/b2.js`, `mobile/b4.js`, `b3.js`) and `backend/rust_engine/target/**` binaries contain old shard strings. A "zero shard references" check will flag them. Untrack or regenerate them as a separate change.

**R17. Cosmetic IDs containing "shard"** (section 1j) live in `users.purchased_items`. A blind search-and-replace would silently remove items people own.

**R18. Surfaces outside the repo:** the Play Store listing, the SYROS prompt (`syros.py:101`; it is in the repo and must change), any social or Discord copy, and the bank QR itself (unchanged).

**R19. Argus revenue is wrong.** It counts only legacy `payments` rows, which manual credits never write, so revenue shows about ₹0. If Phase 2 adds a credit ledger, point Argus at it.

**R20. Dead code.** `UserResponse` / `TokenResponse` (`models/user.py`) and `GET /api/store/purchased-packs` have no callers. Remove them with the shard code, or keep `purchased-packs` returning an empty `shards` list for compatibility (no client reads it).

---

## Decisions needed before Phase 2

1. **PC credit implementation:** build an atomic admin credit endpoint (6d option a), or keep crediting by hand and only remove the shard branches (option b)?
2. **Fix the pre-existing PC purchase bugs in Phase 2?** R5 (a), (b), (d) at minimum; (c) mobile UTR submission is new UI.
3. **Mission claim validation (R1)** before raising mission XP?
4. **W = 400?** And should the level-5 gate check include bot first-defeat XP (R2)?
5. **Prices for the five "both" items** (R21): keep the PC price as is, or raise it?
6. **Mobile "+50 PC" weekly offer** (R10): honour it or remove it?
7. **`archived_pentashards` on account deletion** (R8): purge or keep?
8. **Old-client `shard_price`** (R4a): accept and ignore it during the transition?
