# Single-currency change: Phase 2 report

Branch: `feature/single-currency`. Nothing here has been deployed, and no
script has been run against the production database. Every number below
comes from the code or from in-memory test data.

## 1. Summary

PentaShards are gone from the backend, the web app and the Android app.
ProtoCredits (PC) are the only currency.

- **Store.** Shard packs are no longer sold. The five items that cost
  "PC + PS" now cost their PC price only. The shard balance is gone from the
  nav bar, profile, store and mobile screens.
- **Missions pay XP only.** All XP amounts live in one table,
  `backend/app/core/mission_rewards.py`. The web and mobile apps read
  generated copies of it, and a test fails if the copies drift.
  - Daily missions pay 800 to 1,200 XP (2W to 3W, where W = 400 XP for one
    ranked win).
  - Weekly missions pay 3,200 to 4,800 XP (8W to 12W).
  - Permanent missions keep the amounts they paid before. CHRONICLE still
    pays 200,000 XP, now with no shards.
- **Mission claims are checked on the server.** Before this change the
  server paid any id with the right prefix (audit R1). It now checks:
  - that the mission id exists;
  - that the period is the current one;
  - at most 4 daily and 4 weekly claims per period;
  - for level and rank missions, that the player actually reached the
    level or rank;
  - that a new account claims no more than 6,000 mission XP in its first
    24 hours. That keeps missions alone from reaching level 5, the ranked
    gate.
- **Crediting a payment is now a script, not a hand edit in Atlas.**
  `backend/scripts/credit_upi_payment.py` adds the ProtoCredits and records
  the payment reference in one atomic write, so a UTR can never be credited
  twice. Every credit gets a ledger row. A credit interrupted half-way can
  be finished by running the script again.
- **Payment bugs from the audit are fixed.**
  - R5a: the PRO pack costs ₹399 everywhere.
  - R5b: the web shows the server's error instead of a fake "submitted".
  - R5d: a duplicate-UTR race returns 400, not 500.
  - R5f: mobile banners now cost 499, matching the server.
  - R5g: the Space and Pixel boards now cost 900 on web and mobile.
  - R6: two purchases at once can no longer overspend or charge twice.
- **Old app builds keep working.** API responses still include `shards: 0`
  until 2027-06-30. Shard-only actions get a clear `410 Gone`, and old links
  redirect.
- **Migration scripts are written but have not been run.** They archive
  every shard balance, convert it to XP (no one gains more than 2 levels)
  and remove the field. A rollback script is included.

Checks run:

- backend tests: **59 passed** (`pytest`, in-memory MongoDB);
- web `tsc --noEmit`: clean;
- web production build (`next build --webpack`): passed;
- mobile `tsc --noEmit`: clean;
- the web store, missions, profile and home pages, exercised in the browser
  against the real FastAPI app running on an in-memory database (section 4).

The mobile app was type-checked but not run on a device or emulator.

## 2. Files changed

**Backend**

| File | Change |
|---|---|
| `app/core/legacy_compat.py` (new) | The only place old-client placeholders live: `shards: 0`, removal date 2027-06-30, the 410 message for shard purchases |
| `app/core/packs.py` (new) | ProtoCredit packs, one table (PRO ₹399) |
| `app/core/mission_rewards.py` (new) | Mission XP table and claim rules (replaces the deleted `app/core/mission_xp.py`) |
| `app/core/xp_curve.py` (new) | XP curve helpers shared by game, profile and the migration |
| `app/services/upi_credit.py` (new) | Atomic, idempotent, resumable ProtoCredit crediting |
| `scripts/credit_upi_payment.py` (new) | Ops command line for crediting (`--list`, dry run, `--apply`) |
| `scripts/generate_mission_rewards.py` (new) | Writes `frontend/lib/missionRewards.generated.ts` and `mobile/lib/missionRewards.generated.ts` |
| `app/routers/store.py` | Shard packs and the dead `/purchased-packs` endpoint removed; `upi-submit` returns 410 for shards and 400 for unknown currencies and duplicate-UTR races; `purchase-item` is PC only, conditional and atomic |
| `app/routers/profile.py` | Mission claims rewritten (section 1); payload goes through `legacy_compat` |
| `app/routers/auth.py` | No shards on signup; payload goes through `legacy_compat`; account deletion also removes `protocredit_ledger` and `archived_pentashards` rows (see section 8, R8) |
| `app/routers/argus.py` | Admin revenue counts ProtoCredit rows only; shard bucket removed |
| `app/core/economy_watch.py` | Shard event kinds and shard ceiling removed |
| `app/core/database.py` | Unique index on `protocredit_ledger.ref` |
| `app/models/user.py`, `app/routers/game.py`, `migrate_xp.py` | Shard field and shard arguments removed; shared XP curve |
| `app/routers/syros.py` | SYROS prompt names ProtoCredits as the only currency |
| `tests/` (new), `pytest.ini`, `requirements-dev.txt` | 59 tests: payments, missions, old-client compatibility, migration |

**Web (`frontend/`)**

| File | Change |
|---|---|
| `components/NavBar.tsx` | Shard pill and localStorage shard bonus removed; the currency tour step points at the PC pill |
| `components/ProfileScreen.tsx` | Shard stat tile, mobile shard balance and localStorage bonus removed; delete-account warning mentions ProtoCredits only |
| `components/Storescreen.tsx` | Shard top-up card, shard packs and shard prices removed; theme bundles 2,999 PC; Space/Pixel bundle boards 900; UTR submission shows server errors and shows success only on a 200 |
| `components/MissionsScreen.tsx`, `lib/missionsClient.ts`, `lib/missionsDefinitions.ts`, `lib/missionRewards.generated.ts` (new) | Cards and "Claim all" show the server's XP; shards removed; server errors shown |
| `components/CollectionScreen.tsx` | No `shard_price` sent |
| `app/store/buyps/page.tsx` | Permanent redirect to `/store/buypc` |
| `lib/currencyIcons.ts`, `lib/routes.ts` | Shard icons and the `STORE_BUY_PS` route removed |
| `lib/guidedGames.ts`, `lib/tutorialContent.ts`, `components/PatchNotesScreen.tsx` | Copy: ProtoCredits are the only currency |
| `app/terms`, `app/privacy`, `app/refund` | Legal copy (section 8, R14) |

**Mobile (`mobile/`)**

| File | Change |
|---|---|
| `app/store.tsx`, `lib/store/catalog.ts`, `lib/store/api.ts` | Shard packs, shard prices and the PS wallet chip removed; banners 499; Space/Pixel boards 900; prices in one place |
| `lib/missions.ts`, `app/(tabs)/missions.tsx`, `lib/missionRewards.generated.ts` (new) | XP labels from the server table; the uncredited "+50 PC" beta offer removed (R10); "Claim all" reports server refusals |
| `app/(tabs)/profile.tsx`, `components/CurrencyChip.tsx`, `lib/types.ts` | Shard tile, shard row and `User.shards` removed; chip is PC only |
| `assets/images/penta-shards.png` | Deleted |
| `app/legal/[doc].tsx`, `app/patchnotes.tsx`, `lib/hooks/useProfileSync.ts` | Copy |

**Admin:** `backend/app/routers/argus.py` (above). The web admin screens had no shard UI.

**Ops and migration:** `docs/OPS.md` section 7 (crediting with the script,
legacy shard-pack rows) and section 10;
`currency_migration/config.py`, `migrate_remove_shards.py`, `rollback.py`.

**Left alone on purpose:** cosmetics whose ids contain "shard"
(`piece_snowflake_shard`, `piece_glacier_shard`, the GlacierGrid "shard"
particles; audit section 1j). Players own these items. Also left alone: the
tracked mobile bundles `mobile/b2.js`, `b4.js` and `bundle.js` (R16, section
8).

The app code still mentions shards in only a few places, all on purpose:

- old-client handling (`legacy_compat.py`, the 410 branch and
  `shard_price` note in `store.py`, the `buyps` redirect, and the legacy
  section names in `Storescreen.tsx`);
- the legal sentences saying PentaShards were retired;
- account deletion removing the `archived_pentashards` row.

## 3. Mission XP and level times

W = one ranked series win = **400 XP** (a 3–1 win). Values come from
`backend/app/core/mission_rewards.py`. "Old shards" is what the web card
showed. Only CHRONICLE's shards were ever credited; the rest existed only
in the browser.

**Daily missions** (2W to 3W)

| Mission | Difficulty | Old shards | Old XP | New XP |
|---|---|---|---|---|
| `d_ranked_wins_2` | easy | 10 | 250 | 800 |
| `d_rulebreaker_wins_1` | easy | 10 | 250 | 800 |
| `d_hardbot_wins_1` | medium | 10 | 250 | 1,000 |
| `d_total_wins_3` | easy | 10 | 250 | 800 |
| `d_unranked_wins_2` | easy | 10 | 250 | 800 |
| `d_total_wins_5` | medium | 10 | 250 | 1,000 |
| `d_ranked_wins_3` | medium | 10 | 250 | 1,000 |
| `d_ranked_rulebreaker_wins_2` | hard | 10 | 250 | 1,200 |
| `d_bot_wins_2` | medium | 10 | 250 | 1,000 |
| `d_higher_elo_wins_1` | medium | 10 | 250 | 1,000 |
| `d_streak_ranked_2` | easy | 10 | 250 | 800 |
| `d_total_matches_3` | easy | 10 | 250 | 800 |
| `d_total_wins_2` | easy | 10 | 250 | 800 |
| `d_rulebreaker_wins_2` | hard | 10 | 250 | 1,200 |
| `d_ranked_wins_4` | hard | 10 | 250 | 1,200 |

**Weekly missions** (8W to 12W)

| Mission | Difficulty | Old shards | Old XP | New XP |
|---|---|---|---|---|
| `w_ranked_wins_15` | hard | 100 | 2,500 | 4,800 |
| `w_higher_elo_wins_2` | medium | 75 | 2,500 | 4,000 |
| `w_total_wins_10` | easy | 60 | 2,500 | 3,200 |
| `w_rulebreaker_wins_5` | hard | 80 | 2,500 | 4,800 |
| `w_ranked_wins_12` | hard | 90 | 2,500 | 4,800 |
| `w_total_matches_25` | medium | 70 | 2,500 | 4,000 |
| `w_streak_ranked_5` | hard | 85 | 2,500 | 4,800 |
| `w_rulebreaker_ranked_4` | hard | 95 | 2,500 | 4,800 |
| `w_total_wins_15` | medium | — (mobile only) | 2,500 | 4,000 |
| `w_total_matches_15` | easy | — (mobile only) | 2,500 | 3,200 |

The four mobile daily missions (`d_total_wins_2`, `d_total_wins_3`,
`d_total_matches_3`, `d_total_wins_5`) are in the daily pool above. The
mobile cards showed XP only. Mobile shows exactly 4 dailies and 4 weeklies,
which is also the server's per-period limit.

**Permanent missions.** XP is unchanged; the shard part is removed.
CHRONICLE's 10,000 shards were the only ones the server ever credited.

<details><summary>All 58 permanent missions</summary>

| Mission | Old shards | Old XP | New XP |
|---|---|---|---|
| `perm_level_5` | 15 | 2,740 | 2,740 |
| `perm_level_10` | 15 | 9,617 | 9,617 |
| `perm_level_15` | 15 | 3,882 | 3,882 |
| `perm_level_20` | 15 | 3,718 | 3,718 |
| `perm_level_25` | 15 | 9,453 | 9,453 |
| `perm_level_30` | 15 | 3,062 | 3,062 |
| `perm_level_40` | 15 | 5,364 | 5,364 |
| `perm_level_50` | 15 | 7,666 | 7,666 |
| `perm_level_60` | 15 | 9,968 | 9,968 |
| `perm_level_75` | 19 | 1,335 | 1,335 |
| `perm_level_90` | 23 | 7,560 | 7,560 |
| `perm_level_100` | 25 | 8,401 | 8,401 |
| `perm_level_125` | 31 | 4,312 | 4,312 |
| `perm_level_150` | 38 | 791 | 791 |
| `perm_level_180` | 45 | 6,344 | 6,344 |
| `perm_level_200` | 50 | 6,306 | 6,306 |
| `perm_level_250` | 63 | 6,657 | 6,657 |
| `perm_level_300` | 75 | 1,116 | 1,116 |
| `perm_level_350` | 88 | 4,122 | 4,122 |
| `perm_level_400` | 100 | 4,649 | 4,649 |
| `perm_level_450` | 113 | 1,643 | 1,643 |
| `perm_level_500` | 125 | 9,124 | 9,124 |
| `perm_level_600` | 150 | 3,156 | 3,156 |
| `perm_level_700` | 175 | 5,225 | 5,225 |
| `perm_level_800` | 200 | 3,158 | 3,158 |
| `perm_level_900` | 225 | 3,569 | 3,569 |
| `perm_level_1000` | 250 | 6,128 | 6,128 |
| `perm_rank_advanced` | 200 | 9,129 | 9,129 |
| `perm_rank_professional` | 200 | 5,784 | 5,784 |
| `perm_rank_emerald` | 220 | 1,369 | 1,369 |
| `perm_rank_master` | 240 | 1,314 | 1,314 |
| `perm_rank_legend` | 10,000 (actually credited) | 200,000 | 200,000 |
| `perm_ranked_winstreak_10` | 320 | 8,158 | 8,158 |
| `perm_ranked_wins_10` | 20 | 3,767 | 3,767 |
| `perm_ranked_wins_25` | 45 | 930 | 930 |
| `perm_ranked_wins_50` | 90 | 1,816 | 1,816 |
| `perm_ranked_wins_75` | 135 | 4,930 | 4,930 |
| `perm_ranked_wins_100` | 180 | 4,556 | 4,556 |
| `perm_ranked_wins_150` | 260 | 9,208 | 9,208 |
| `perm_ranked_wins_200` | 260 | 9,746 | 9,746 |
| `perm_ranked_wins_300` | 260 | 6,213 | 6,213 |
| `perm_ranked_wins_400` | 260 | 3,612 | 3,612 |
| `perm_ranked_wins_500` | 260 | 3,037 | 3,037 |
| `perm_total_wins_10` | — (mobile only) | 9,207 | 9,207 |
| `perm_total_wins_20` | 28 | 7,501 | 7,501 |
| `perm_total_wins_40` | 56 | 4,954 | 4,954 |
| `perm_total_wins_50` | — (mobile only) | 7,256 | 7,256 |
| `perm_total_wins_60` | 84 | 2,008 | 2,008 |
| `perm_total_wins_80` | 112 | 761 | 761 |
| `perm_total_wins_100` | 140 | 2,763 | 2,763 |
| `perm_total_wins_150` | 210 | 6,711 | 6,711 |
| `perm_total_wins_200` | 240 | 887 | 887 |
| `perm_ranked_play_25` | 28 | 7,012 | 7,012 |
| `perm_ranked_play_50` | 55 | 2,843 | 2,843 |
| `perm_ranked_play_100` | 110 | 7,000 | 7,000 |
| `perm_ranked_play_150` | 165 | 505 | 505 |
| `perm_ranked_play_200` | 220 | 1,032 | 1,032 |
| `perm_ranked_play_300` | 220 | 5,507 | 5,507 |

</details>

**Level times, before and after.** "Normal play" uses the audit's
assumptions (AUDIT.md 7e):

- 6 PvP series a day, 3 won (400 XP each) and 3 lost (200 XP each), so
  1,800 XP a day;
- 3 of the 4 dailies claimed each day;
- 2 weeklies claimed a week;
- every series is ranked once the player reaches level 5;
- one-time permanent missions for level, total wins, ranked wins and ranked
  matches played are claimed on the day they're reached;
- rank (ELO) missions and bot first-defeat bonuses are left out.

"Before" means honest play: the old server's bug that paid missions without
checking progress (R1) is ignored. Days are counted from account creation;
a level reached on day 2 shows as 2. Computed by simulation from the code.

| Reach (total XP) | Matches only | Before: matches + missions | After: matches + missions |
|---|---|---|---|
| Level 5 (7,000) | 4 days | 3 days | 2 days |
| Level 10 (27,000) | 15 days | 5 days | 4 days |
| Level 20 (104,500) | 59 days | 17 days | 11 days |

The same comparison without the one-time permanent missions, to show what
the daily and weekly increase alone does:

| Reach | Before | After |
|---|---|---|
| Level 5 | 3 days | 2 days |
| Level 10 | 9 days | 5 days |
| Level 20 | 33 days | 18 days |

**Gate check (spec 6.3): passes.**

- **Missions alone can't unlock ranked in 24 hours.** Level 5 needs 7,000
  total XP, and an account younger than 24 hours can claim at most 6,000
  mission XP (`NEW_ACCOUNT_MISSION_XP_CAP`). This holds whatever missions
  are claimed. The cap counts XP in the user document, so it holds across
  parallel claims too. Tests:
  - `test_gate_check_missions_alone_cannot_reach_level_5_in_24_hours`;
  - `test_new_account_mission_xp_is_capped_for_24_hours`.
- **Not part of this check (R2):** the bot first-defeat bonuses still lift
  a new account to level 5 in minutes (baltazar + salazar + jr = 7,000 XP).
  That was true before this change and is unchanged. See section 8.

**Final values:** daily 800 / 1,000 / 1,200 (easy / medium / hard), weekly
3,200 / 4,000 / 4,800, new-account cap 6,000 XP for 24 hours, at most 4
daily and 4 weekly claims per period. Permanent amounts are unchanged.

## 4. Payment flow, before and after

**Before** (audit section 6):

1. The player pays by UPI and submits the UTR with `POST
   /api/store/upi-submit` (web only; mobile has no UTR form). A `pending`
   row lands in `upi_payments`.
2. The same endpoint also sold shard packs (`currency_type: "shards"`).
3. Ops checked the bank statement, then edited the user's balance and the
   row's status by hand in Atlas. There was no ledger, and nothing stopped
   a double credit.

Known faults:

- the PRO pack was ₹399 in the apps but ₹349 on the server, so every web
  PRO submission was rejected;
- the web hid that error and showed "submitted";
- a duplicate-UTR race returned 500;
- mobile banner and Space/Pixel board prices didn't match the server, so
  those purchases failed;
- `purchase-item` could overspend in a race.

**After:**

1. `upi-submit` accepts ProtoCredits only.
   - `currency_type: "shards"` returns 410 with a message telling anyone
     who already paid to contact support.
   - Any other unknown currency returns 400.
   - Amounts are checked against `app/core/packs.py` (PRO ₹399).
   - A duplicate UTR returns a clean 400, including when two submissions
     race.
2. The web shows the server's message when a submission fails, and shows
   "Payment Submitted" only after a 200. Checked in the browser: the first
   submission of a test UTR showed "Payment Submitted"; submitting the same
   UTR again showed "This UTR has already been submitted…" and no success
   screen.
3. Ops credits with `python scripts/credit_upi_payment.py --utr <UTR>
   --apply --operator <name>`. Steps are in `docs/OPS.md` section 7.
   - **One atomic write.** `$inc protocredits` and `$push` of the reference
     into `protocredit_credits` happen in a single update, which only
     matches if that reference isn't already there. A credit can never
     happen twice and never half.
   - **Statuses** move `pending → crediting → paid`, or to `credit_failed`
     (for example, the account was deleted). Nothing is marked `paid`
     without a credit.
   - **Ledger:** one `protocredit_ledger` row per credit, with a unique
     index on `ref`.
   - **Refusals:** the script refuses legacy shard-pack rows, amount
     mismatches, and rows already marked `paid` by hand with no credit
     record.
4. `purchase-item` deducts PC in one conditional update (enough balance,
   item not owned). The client's price must match the server's price. A
   legacy `shard_price` from old apps is ignored.

**Payment tests: all pass** (`backend/tests/test_payments.py`, 24 tests,
plus price-parity tests in `test_legacy_compat.py`):

| Spec 8 requirement | Test(s) | Result |
|---|---|---|
| Normal purchase | `test_normal_purchase_credits_once_with_ledger`, `test_submit_pro_pack_at_399_is_recorded_pending` | pass |
| Retry of the same purchase | `test_retry_of_same_purchase_does_not_credit_twice`, `test_submit_same_utr_twice_is_rejected` | pass |
| Two simultaneous requests, same reference | `test_two_simultaneous_credits_of_same_utr_credit_once`, `test_submit_utr_race_returns_400_not_500` | pass |
| Purchase on an old user document (shard field present) | `test_purchase_on_old_user_doc_with_shard_field` | pass |
| Purchase on a new document (no shard field) | `test_purchase_on_new_user_without_shard_field` | pass |
| Pending purchase from before the migration | `test_pending_purchase_from_before_migration_completes_after_it` | pass |
| Failure in the middle of crediting | `test_failure_in_the_middle_leaves_visible_state_and_resumes`, `test_failure_before_the_credit_write_credits_nothing` | pass |
| Credit failure is visible, never "paid" | `test_deleted_user_marks_row_failed_not_paid`, `test_row_paid_by_hand_before_the_script_is_not_credited_again` | pass |
| Old shard-pack orders not auto-processed | `test_legacy_shard_pack_row_is_refused`, `test_submit_shard_pack_is_gone` | pass |
| Others | `test_submit_old_pro_price_is_rejected`, `test_submit_unknown_currency_is_rejected`, `test_amount_mismatch_is_refused`, `test_purchase_item_debits_protocredits_only`, `test_old_client_shard_price_is_ignored`, `test_purchase_item_with_wrong_price_is_rejected`, `test_purchase_item_insufficient_balance`, `test_parallel_purchases_cannot_overspend`, `test_same_item_bought_twice_in_parallel_charges_once`, `test_web_and_mobile_pack_prices_match_the_server`, `test_web_item_prices_match_the_server`, `test_mobile_item_prices_match_the_server` | pass |

Atomicity uses a single-document update, not a multi-document transaction,
so it doesn't need a replica set. The in-memory test database
(mongomock-motor) runs the same update filters.

## 5. Old-client compatibility (remove after 2027-06-30)

All in one place, `backend/app/core/legacy_compat.py`
(`LEGACY_REMOVE_AFTER = "2027-06-30"`):

| What | Why |
|---|---|
| `shards: 0` in `/api/profile/me` and auth payloads | Old mobile builds call `user.shards.toLocaleString()` on the Profile tab and crash without it (audit R4a). It is always 0, never the old balance |
| `upi-submit` with `currency_type: "shards"` → `410 Gone` + message | Old builds still show shard packs |
| A legacy `shard_price` in `purchase-item` is ignored | Old builds send `shard_price: 700` / `50`; without this they couldn't buy themes or the Wraith King coin |
| `/store/buyps` redirects to `/store/buypc` | Old links and bookmarks |

There is **no force-update or minimum-version check** in the backend or the
app (R3). As the spec asked, I didn't build one. The placeholders have to
stay until most players have updated on their own.

Old mobile builds still show the PentaShards top-up tab and the QR. Those
builds have no UTR form, so a player who pays for a shard pack there will
contact support. `docs/OPS.md` section 7 says how to handle it.

## 6. Migration dry run

There is no local or staging copy of the database in this environment, and
production is off limits. So this dry run used a synthetic in-memory dataset
built to cover each case. **Run the real dry run on a restored copy before
`--apply`** (section 8).

Settings (`currency_migration/config.py`): `XP_PER_SHARD = 10`,
`MAX_LEVELS_GAINED = 2`.

```
== migrate_remove_shards DRY RUN (nothing written), run 00511abd5fb4 ==
000000000000000000000002 zero_balance         shards=       0 -> +      0 XP  level 4 -> 4
000000000000000000000003 casual               shards=     120 -> +   1200 XP  level 6 -> 6
000000000000000000000004 regular              shards=    1500 -> +  11500 XP  level 12 -> 14 (capped)
000000000000000000000005 whale_capped         shards=   40000 -> +   9500 XP  level 8 -> 10 (capped)
000000000000000000000006 chronicle_once       shards=   10250 -> +  36500 XP  level 40 -> 42 (capped)
000000000000000000000007 chronicle_twice      shards=   20000 -> +   3500 XP  level 2 -> 4 (capped)
000000000000000000000008 negative             shards=     -30 -> +      0 XP  level 5 -> 5 (negative balance: archived, no XP)

Users with a shards field:  7
Users changed:              0
Total shards archived:      71870
Total XP granted:           62200
Grants cut by level cap:    4
Negative balances:          1
Skipped (--skip-users):     0
Errors:                     0

CHRONICLE claimed more than once (each claim paid 10,000 shards; likely exploit):
  000000000000000000000007 chronicle_twice: 2 claims
Consider re-running with --skip-users for these accounts.

Shard-pack UPI payments (handle each by hand; this script doesn't touch them):
  2026-12-16 12:00:00 utr=300000000001 user=000000000000000000000003 pack=plus INR 99 status=pending

(after dry run: users still holding a shards field = 7, archive rows = 0)
```

The user with no `shards` field isn't listed: there is nothing to convert.
In a dry run, "Users changed" is always 0 and "Total shards archived" means
"would be archived".

How the scripts work (tests in `backend/tests/test_migration.py`):

- **Archive first.** Each user's balance and shard history go into
  `archived_pentashards` before anything else is written.
- **Then convert.** The XP is granted and `shards` removed in one
  conditional update.
- **Safe to re-run.** A second run skips migrated users.
- **Exploit accounts.** `--skip-users file` archives the listed accounts
  without granting XP.
- **Rollback.** `rollback.py` restores balances and takes back the granted
  XP (`--keep-xp` keeps it).

While running this dry run I found and fixed a crash: the summary printed
"₹", which a default Windows console (cp1252) can't encode. Both scripts
now print "INR", and a test guards it.

## 7. Store items

| Item | Before | After |
|---|---|---|
| Space Theme bundle (web: theme + Space board) | 2,999 PC + 1,000 PS | **2,999 PC** (theme 2,099 + board 900) |
| Pixel Theme bundle (web) | 2,999 PC + 1,000 PS | **2,999 PC** |
| Space / Pixel Theme (mobile, theme only) | 2,099 PC + 700 PS | **2,099 PC** |
| Space / Pixel board | 900 PC + 300 PS | **900 PC** |
| Wraith King coin | 299 PC + 50 PS | **299 PC** |
| PentaShard packs (web and mobile) | ₹24–₹399 | **Removed** |

- **Cheaper as a result (audit R21).** These five items keep their PC price
  and lose the PS part, so they're cheaper than before. I kept the PC
  prices as they were (the spec's default). Say if you want them raised.
- **Price drift fixed.**
  - Mobile banners went from 299 to **499** (the server always charged
    499, so every mobile banner purchase failed).
  - The Space and Pixel grid bundles (board + pieces) on web and mobile
    sent 1,599 for the board while the server expects 900, so those
    purchases failed. They now cost **1,499 PC** (900 + 599).
  - Tests now check every web and mobile price against the server.
- **No item was hidden.** No item was priced in shards only.
- **Owned items are untouched.** Ownership never changes.

## 8. What you need to do by hand

**Before deploying**

1. Review and merge `feature/single-currency`. Nothing is pushed beyond the
   branch, and there is no PR yet.
2. **Legal (R14).**
   - Terms, Privacy and Refund (web and mobile) now name ProtoCredits as the
     only currency and say PentaShards were retired and converted to XP.
   - I didn't bump `CURRENT_LEGAL_VERSION` (`backend/app/routers/auth.py`)
     or the web `LEGAL_VERSION`. A bump makes `purchase-item` and
     `upi-submit` return 403 until each user re-accepts, and old mobile
     builds may not handle that well.
   - I also left the "Effective Date" lines unchanged. The Terms promise 14
     days' notice of material changes. Decide the effective date and
     whether to bump.
3. **Decisions I made, for you to confirm:**
   - **R8:** account deletion now also removes the user's
     `protocredit_ledger` rows and `archived_pentashards` row, in line with
     the existing deletion of `payments` / `upi_payments`. If you need to
     keep financial records, change all four together.
   - **R10:** the mobile "+50 ProtoCredits" weekly offer was never
     credited. I removed it rather than honouring it.
   - **Migration rate:** 10 XP per shard, capped at +2 levels. Change
     `currency_migration/config.py` after seeing the real dry run.

**Deploy order** (spec section 9)

1. **Backend first.** It includes the compatibility fields, so old apps
   keep working.
2. **Migration:**
   - Restore a copy of production to local or staging.
   - Run `MONGO_URI=<copy> python currency_migration/migrate_remove_shards.py`
     (dry run) and review it.
   - Decide on accounts that claimed CHRONICLE more than once
     (`--skip-users`).
   - Then run on production with `--apply --confirm-db pentaprotocol`.
     Back up first (`docs/OPS.md` section 1).
3. **Handle by hand.**
   - Every shard-pack row the dry run lists (`docs/OPS.md` section 7).
   - Players who paid ₹399 for the PRO pack and were rejected by the old
     ₹349 check. They have no `upi_payments` row; find them with
     `db.security_events.find({event_type: "payment.fail", "meta.reason":
     "amount_mismatch"})` and match against the bank statement.
4. **Release the new web build.**
5. **Build and publish the Android app** (EAS → Play Store). There is no
   force-update, so players move over as they update.
6. **After most players have updated, and not before 2027-06-30:** remove
   `backend/app/core/legacy_compat.py` and its call sites, the
   `shard_price` tolerance and `frontend/app/store/buyps/`.

**Communication**

- **R9.** Web players saw "server shards + localStorage mission shards".
  The localStorage part was never real and is now gone. Expect "my shards
  vanished" reports; say so in the patch notes.
- **R18.** Update the Play Store listing and any Discord or social copy
  that mentions PentaShards.

**Still open, not changed here**

- **R2.** Bot first-defeat XP still unlocks ranked in minutes. Unranked-bot
  series XP is still reported by the client.
- **R7.** XP awards from matches and bots still read, compute, then `$set`,
  so one can overwrite another (mission claims now use a guarded update).
  Larger mission XP makes a lost update cost more.
- **R5c.** Mobile has no UTR form, so mobile players can't submit a
  payment. Building one is new UI.
- **R13.** `backend/server_log.txt` is tracked in git and holds part of the
  old Atlas credentials. The cluster is deleted, but the file should be
  removed and the history considered.
- **R16.** `mobile/b2.js`, `b4.js` and `bundle.js` (about 12 MB each) are
  tracked build output that still contains shard strings. Untrack them
  separately.
- **Found during the browser check, not related to currency.** The web
  profile page fires about 230 `GET /api/profile/me` requests in its first
  2 seconds. The fetch effect in `ProfileScreen.tsx` depends on `user` and
  calls `updateUser`, which replaces `user`. This code is unchanged by this
  branch.
- **Audit correction.** The audit's total of web permanent-mission shards
  (16,545) is 3 short. JavaScript rounds .5 up, so `perm_level_90`, `_250`
  and `_450` showed 23, 63 and 113 shards, not 22, 62 and 112. The table
  above uses the corrected values (16,548).
