"""Summarise a pilot run into results/pilot/pilot_report.md.

Usage: python -m sim.pilot_report <pilot run dir> [--timing <timing run dir>] [--k4 <pilot run dir with K=4>]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import pandas as pd

from .bots import BOT_LABEL
from .conditions import PILOT_CONDITIONS as CONDITIONS, STRENGTHS  # the spec's 8 conditions
from .paths import RESULTS_DIR, RESEARCH_DIR

FULL_GAMES = 2500


def load_run(run_dir: Path) -> pd.DataFrame:
    frames = [pd.read_csv(p, dtype={"move_sequence": str, "banned_patterns": str, "x_error": str})
              for p in sorted(run_dir.glob("*.csv"))]
    if not frames:
        raise SystemExit(f"no CSVs in {run_dir}")
    df = pd.concat(frames, ignore_index=True)
    for col in ("move_sequence", "banned_patterns", "x_error", "winning_pattern_id"):
        df[col] = df[col].fillna("")
    return df


def load_replay(run_dir: Path | None) -> dict | None:
    """timeout_replay.json written by ``python -m sim.replay_timeouts`` (None if absent)."""
    if run_dir is None or not (run_dir / "timeout_replay.json").exists():
        return None
    return json.loads((run_dir / "timeout_replay.json").read_text(encoding="utf-8"))


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def per_condition(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (cid, strength), g in df.groupby(["condition_id", "strength"], sort=False):
        n = len(g)
        res = g["result"].value_counts()
        p1, p2, dr = res.get("P1_win", 0), res.get("P2_win", 0), res.get("draw", 0)
        decisive = p1 + p2
        lo, hi = wilson(p1, n)
        wt = g.loc[g["result"].isin(["P1_win", "P2_win"]), "win_type"].value_counts()
        rows.append({
            "condition": cid, "strength": strength, "games": n,
            "P1_win": p1, "P2_win": p2, "draw": dr,
            "aborted": res.get("aborted", 0), "bot_timeout": res.get("bot_timeout", 0), "error": res.get("error", 0),
            "P1_rate": p1 / n if n else float("nan"), "P1_lo": lo, "P1_hi": hi,
            "P1_rate_decisive": p1 / decisive if decisive else float("nan"),
            "pattern": wt.get("pattern", 0), "line": wt.get("line", 0), "chain": wt.get("chain", 0),
            "mean_moves": g["num_moves"].mean(),
            "mean_s": g["duration_ms"].mean() / 1000, "median_s": g["duration_ms"].median() / 1000,
            "max_s": g["duration_ms"].max() / 1000, "max_move_s": g["x_max_move_ms"].max() / 1000,
            "unique_pct": 100.0 * g["move_sequence"].nunique() / n,
            "centre_first": (g["centre_played_first_move"].astype(str).str.lower() == "true").sum(),
            "double_turn": (g["double_turn_triggered"].astype(str).str.lower() == "true").sum(),
            "redraws": int(g["x_opening_redraws"].sum()),
            # games that ran until every playable cell was filled (N*N, or N*N-1 with the centre blocked)
            "full_board_pct": 100.0 * (g["num_moves"] == (int(str(g["board"].iloc[0])[0]) ** 2
                                                          - (1 if CONDITIONS[cid].block else 0))).mean(),
        })
    order = {c: i for i, c in enumerate(CONDITIONS)}
    return pd.DataFrame(rows).sort_values(by="condition", key=lambda s: s.map(order)).reset_index(drop=True)


def paired_diff(df: pd.DataFrame, a: str, b: str) -> tuple[int, int, int]:
    """(# paired games, # with different move sequences, # with different results)."""
    x = df[df.condition_id == a].set_index("game_id")
    y = df[df.condition_id == b].set_index("game_id")
    common = x.index.intersection(y.index)
    seq = int((x.loc[common, "move_sequence"] != y.loc[common, "move_sequence"]).sum())
    res = int((x.loc[common, "result"] != y.loc[common, "result"]).sum())
    return len(common), seq, res


def expected_unique_pct(m: float, n: int) -> float:
    """Expected % of distinct sequences when n games draw from m equally likely openings."""
    return 100.0 * m * (1 - (1 - 1 / m) ** n) / n


def opening_space(board: int, k: int) -> int:
    cells = board * board
    return math.prod(cells - j for j in range(k))


def fmt_pct(x):
    return "n/a" if x != x else f"{100 * x:.1f}%"


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def build(pilot_dir: Path, timing_dir: Path | None, k4_dir: Path | None) -> str:
    meta = json.loads((pilot_dir / "run_meta.json").read_text(encoding="utf-8"))
    df = load_run(pilot_dir)
    summ = per_condition(df)
    k = meta["k"]
    workers = meta["workers"]
    calib = meta["calibration"]["bots"]
    rel = lambda p: p.relative_to(RESEARCH_DIR).as_posix()  # noqa: E731

    L: list[str] = []
    A = L.append
    A("# Pilot report: first-player advantage simulation")
    A("")
    A(f"Pilot run: `{rel(pilot_dir)}` (created {meta['created']}, git `{meta['git_commit'][:10]}`).  ")
    A(f"{meta['games']} games per condition, **lower strength only**, K = {k} random opening plies, "
      f"{workers} worker processes, master seed {meta['master_seed']}.")
    A("")
    A("**Status: pilot only. The full runs have not been started and are waiting for your approval.**")
    A("")

    # ---------------------------------------------------------------- headline
    total = len(df)
    A("## 1. Headline numbers")
    A("")
    A(f"* Games played: {total}. Aborted: {(df.result == 'aborted').sum()}, bot timeouts: "
      f"{(df.result == 'bot_timeout').sum()}, errors: {(df.result == 'error').sum()}.")
    A(f"* Slowest single bot move: {df['x_max_move_ms'].max() / 1000:.2f} s (limit 5 s).")
    traw = load_run(timing_dir) if timing_dir is not None else None
    replay = load_replay(timing_dir)
    if traw is not None:
        n_to = int((traw.result == "bot_timeout").sum())
        line = (f"* Higher-strength timing sample (not part of the pilot): {n_to} of {len(traw)} games hit the "
                "5 s move limit (`bot_timeout`)")
        if n_to and replay and replay["games"]:
            ok = sum(g["replay_result"] in ("P1_win", "P2_win", "draw") for g in replay["games"])
            line += (f". Replayed alone in one process, {ok} of {len(replay['games'])} finish normally, so the "
                     "timeouts come from parallel CPU load. See section 9 and decision 6.")
        elif n_to:
            line += ". See section 9."
        else:
            line += "."
        A(line)
    uniq_fail = summ[summ.unique_pct < 95]
    if len(uniq_fail):
        A(f"* Unique games: **below 95% in {len(uniq_fail)} of {len(summ)} conditions** at K = {k} "
          f"(lowest {summ.unique_pct.min():.0f}%). Per spec, K must be raised to 4 (see section 4).")
    else:
        A(f"* Unique games: at least 95% in every condition at K = {k} (lowest {summ.unique_pct.min():.0f}%). "
          "This does not carry over to 2,500 games (see section 4).")
    A("")

    # ---------------------------------------------------------------- table
    A("## 2. Per-condition pilot results (lower strength)")
    A("")
    A("Win rates from 100 games have roughly ±10 percentage-point uncertainty. They are shown to check the "
      "pipeline, **not as findings**.")
    A("")
    rows = []
    for r in summ.itertuples():
        rows.append([r.condition, r.strength, r.games, r.P1_win, r.P2_win, r.draw,
                     r.aborted + r.bot_timeout + r.error,
                     f"{fmt_pct(r.P1_rate)} [{fmt_pct(r.P1_lo)}, {fmt_pct(r.P1_hi)}]",
                     f"{r.pattern}/{r.line}/{r.chain}", f"{r.mean_moves:.1f}",
                     f"{r.mean_s:.1f} / {r.median_s:.1f}", f"{r.unique_pct:.0f}%",
                     r.centre_first, r.double_turn, r.redraws])
    A(md_table(["Condition", "Bot", "Games", "P1 win", "P2 win", "Draw", "Abort/TO/Err",
                "P1 rate [95% Wilson]", "Pattern/Line/Chain", "Moves", "Time/game s (mean/median)",
                "Unique", "Centre 1st", "Double turn", "Redraws"], rows))
    A("")
    A("*Centre 1st*: games whose first (random) move was the centre. *Redraws*: opening draws that hit the "
      "blocked centre and took the next cell of the seeded order instead.")
    A("")
    A("### Early observations (pipeline checks, not findings)")
    A("")
    for r in summ.itertuples():
        decisive = r.P1_win + r.P2_win
        A(f"* **{r.condition}**: {r.full_board_pct:.0f}% of games filled the board; wins by pattern / line / "
          f"chain = {r.pattern} / {r.line} / {r.chain} of {decisive}; draws {r.draw}.")
    b7 = summ[summ.condition.str.startswith("B7")]
    if len(b7) and (b7.pattern + b7.line).sum() == 0:
        A("")
        A("**On 7×7 at the lower strength (RustHardBot7), no game was won by a pattern or a line**: every game "
          "ran to the full board and was settled by the full-board chain rule (or drawn). The bots block every "
          "shape and line threat, so 7×7 results at this strength measure who builds the 20-stone path, not "
          "pattern play. Under BLOCK the end-of-game rule is the research extension (resolution at N×N−1 "
          "stones), so BLOCK outcomes depend directly on that choice.")
    A("")

    # ---------------------------------------------------------------- FREE vs PEN
    A("## 3. FREE vs PEN differ in very few games")
    A("")
    rows = []
    for b in (5, 7):
        for other in ("PEN", "BLOCK"):
            n, seq, res = paired_diff(df, f"B{b}-FREE", f"B{b}-{other}")
            rows.append([f"B{b}-FREE vs B{b}-{other}", n, seq, f"{100 * seq / n:.0f}%" if n else "n/a", res])
    A(md_table(["Pair (same seeds)", "Paired games", "Different move sequence", "Share", "Different result"], rows))
    A("")
    A("With paired seeds and deterministic bots, a PEN game is identical to its FREE twin unless the random "
      "first move lands on the centre (1/25 = 4% on 5×5, 1/49 = 2% on 7×7). The bots never choose move 1 "
      "themselves when K ≥ 1, so under the spec's design **FREE vs PEN measures the penalty in only about "
      "4% (5×5) / 2% (7×7) of games**: about 100 / 50 of 2,500. That comparison will have very little "
      "statistical power. BLOCK differs in every game because the centre stays unplayable all game.")
    A("")

    # ---------------------------------------------------------------- uniqueness
    A("## 4. Unique games and the K value")
    A("")
    A("Bots are deterministic here (section 6), so a game is fully determined by its opening plies and "
      "pattern draw. The number of distinct games is capped by the number of distinct openings:")
    A("")
    rows = []
    k4_floor = min(expected_unique_pct(opening_space(b, 4) * (4 if b == 5 else 1), FULL_GAMES) for b in (5, 6, 7))
    for b in (5, 6, 7):
        for kk in (2, 4):
            m = opening_space(b, kk)
            mult = 4 if b == 5 else 1  # 5x5 draws one of 4 active pattern sets per game
            rows.append([f"{b}×{b}", kk, f"{m:,}", f"{expected_unique_pct(m * mult, 100):.1f}%",
                         f"{expected_unique_pct(m * mult, FULL_GAMES):.1f}%"])
    A(md_table(["Board", "K", "Distinct openings", "Expected unique @100", "Expected unique @2,500"], rows))
    A("")
    A("(5×5 counts the 4 possible active-pattern sets too; 7×7 BAN2 has 15 ban pairs, which helps only "
      "that condition.) **K = 2 cannot reach 95% unique games at 2,500 games on any board** (about 62% at "
      "best), so passing the 100-game pilot check at K = 2 would be misleading. K = 4 gives at least "
      f"{k4_floor:.1f}% everywhere. **Recommendation: run the full experiment with K = 4.**")
    if k4_dir is not None:
        d4 = per_condition(load_run(k4_dir))
        A("")
        A(f"Pilot repeated with K = 4 (`{rel(k4_dir)}`):")
        A("")
        A(md_table(["Condition", "Unique @K=4", "P1 rate", "Mean moves", "Time/game s"],
                   [[r.condition, f"{r.unique_pct:.0f}%", fmt_pct(r.P1_rate), f"{r.mean_moves:.1f}",
                     f"{r.mean_s:.1f}"] for r in d4.itertuples()]))
    A("")

    # ---------------------------------------------------------------- timing
    A("## 5. Time per game and full-run estimate")
    A("")
    est_rows = []
    tdf = per_condition(load_run(timing_dir)) if timing_dir is not None else None
    t_k = json.loads((timing_dir / "run_meta.json").read_text(encoding="utf-8"))["k"] if timing_dir else None
    lo_src = per_condition(load_run(k4_dir)) if k4_dir is not None else summ
    total_cpu = 0.0
    for b, (lo, hi) in STRENGTHS.items():
        conds = [c for c in CONDITIONS if CONDITIONS[c].board == b]
        lo_s = lo_src[lo_src.condition.isin(conds)]["mean_s"].mean()
        hi_s = tdf[tdf.condition.isin(conds)]["mean_s"].mean() if tdf is not None else float("nan")
        for name, secs in ((lo, lo_s), (hi, hi_s)):
            cpu = secs * FULL_GAMES * len(conds)
            if cpu == cpu:
                total_cpu += cpu
            est_rows.append([f"{b}×{b}", name, len(conds), f"{secs:.1f}" if secs == secs else "n/a",
                             f"{cpu / 3600:.1f}" if cpu == cpu else "n/a",
                             f"{cpu / workers / 3600:.1f}" if cpu == cpu else "n/a"])
    A(md_table(["Board", "Bot", "Conditions", "Mean s/game (measured)", "CPU-hours @2,500/cond",
                f"Wall hours @{workers} workers"], est_rows))
    A("")
    A(f"**Estimated full run: about {total_cpu / workers / 3600:.0f} hours wall time with {workers} "
      f"workers** ({total_cpu / 3600:.0f} worker-hours), i.e. "
      f"{FULL_GAMES * 2 * len(CONDITIONS):,} games. Seconds per game were measured inside workers while "
      f"{workers} ran at once, so they include the parallel slowdown. Lower-strength figures come from the "
      + ("K = 4 pilot (the recommended setting). " if k4_dir is not None else "pilot. ")
      + ("Higher-strength figures come from a separate small timing sample "
         f"(`{rel(timing_dir)}`, {int(tdf.games.iloc[0])} games per condition at K = {t_k}, not part of the "
         "pilot). 12 games per condition is a small sample, so treat the higher-strength hours as roughly "
         "±25%."
         + (" Games that hit the move limit stopped early, so those means are slightly low."
            if (tdf.bot_timeout.sum() if tdf is not None else 0) else "")
         if tdf is not None else "No higher-strength timing sample was run."))
    if tdf is not None:
        A("")
        A("Timing sample (higher strength), for reference only: 12 games cannot support any win-rate claim.")
        A("")
        A(md_table(["Condition", "Bot", "Games", "Mean s/game", "Max move s", "Full board", "P1/P2/draw",
                    "Abort/TO/Err"],
                   [[r.condition, r.strength, r.games, f"{r.mean_s:.1f}", f"{r.max_move_s:.2f}",
                     f"{r.full_board_pct:.0f}%", f"{r.P1_win}/{r.P2_win}/{r.draw}",
                     r.aborted + r.bot_timeout + r.error] for r in tdf.itertuples()]))
    A("")

    # ---------------------------------------------------------------- engines
    A("## 6. Engines, determinism and calibration")
    A("")
    A(f"* 6×6 / 7×7 engine: **{meta['engine_6x6_7x7']}**. No Rust toolchain is installed, so the crate was "
      "not rebuilt. The committed release build `backend/rust_engine/target/release/penta_engine.dll` (added in "
      "the same commit, 28e9e00, as the latest Rust source change) is copied byte-for-byte to "
      f"`research/.engine/penta_engine.pyd` and imported in-process. sha256 `{meta['dll_sha256']}`. "
      "The committed wheel in `target/wheels` is older than the source and was not used.")
    A("* 5×5 engine: Python `BotEngine` from `app/routers/bot.py` (as the spec says).")
    A("* **Every bot stops on a wall-clock budget** (1.0 s; Danger 1.5 s), which makes games depend on CPU "
      "load and breaks 'same seed, same game'. Without editing any bot, the simulation replaces the clock the "
      "bots read: the `time` name inside the imported bot modules, and the `QueryPerformanceCounter` import of "
      "the loaded Rust module (patched in memory only). Each clock read advances virtual time by a fixed "
      "step, so the budget becomes a fixed amount of search work: reproducible and independent of load. "
      "The step is calibrated so one virtual second equals one real second of search on this machine "
      "(single process, unloaded), **separately for each stone count**, using positions from real bot games. "
      "The cost per search node changes a lot during a game. Danger, for example, reads the clock about 1,000 "
      "times per second of search up to about 26 stones, but only about 200–300 times from 28 stones on, "
      "because its evaluation adds a path search once a searched position reaches 35 stones. Before each move "
      "the wrapper picks the rate for the root position's stone count, so the step still depends only on the "
      "position. Each count's rate is the **lower quartile** of its budget-bound positions: positions with "
      "the same count still differ by up to about 2×, and the lower quartile keeps the expensive ones near "
      "production's real-time cutoff, at the price of slightly less search on cheap ones. A count with fewer "
      "than 2 budget-bound positions (searches that finish early anyway) uses the bot's overall rate.")
    A("")

    def band_summary(v):
        own = [b for b in v.get("buckets", []) if b.get("calls_per_sec")]
        if not own:
            return "none (always finishes early)"
        return (f"{len(own)} counts ({own[0]['lo']}–{own[-1]['hi']} stones), "
                f"{min(b['calls_per_sec'] for b in own):,.0f}–{max(b['calls_per_sec'] for b in own):,.0f}")

    rows = [[k_, BOT_LABEL.get(k_, k_), f"{v['calls_per_sec']:,.0f}", band_summary(v),
             v.get("positions", ""), v["budget_bound_positions"],
             f"{v['real_median_move_s']} / {v['virtual_median_move_s']}",
             f"{v.get('real_max_move_s', '')} / {v.get('virtual_max_move_s', '')}", v["virtual_vs_real_same_move"]]
            for k_, v in calib.items() if k_.startswith(("py5", "rust"))]
    A(md_table(["Bot key", "Production bot", "Reads/s (overall)", "Stone counts with own rate: range of reads/s",
                "Positions", "Budget-bound", "Median move s real / virtual", "Max move s real / virtual",
                "Same move virtual vs real"], rows))
    A("")
    A("Full per-count rates are in each run's `run_meta.json` and in `sim/calibration.json`. 'Same move' can "
      "never be guaranteed at 100%, because the real-clock bot is itself not repeatable near its cutoff. "
      "Under 12 parallel workers each virtual second takes longer in real time, but the search work per move "
      "stays the same.")
    A("* **Calibration v1 was replaced.** The first calibration used one rate per bot, measured on positions "
      "with at most 20 stones. In the first higher-strength timing sample, all 48 Danger games (around ply 27) "
      "and 1 Machine God game hit the 5 s move limit, because late-game nodes are far more expensive. Those "
      "runs, and the two pilots made with v1, are kept unchanged in `results/pilot/superseded/` with a README. "
      "Everything in this report uses calibration v2.")
    A("* Random tie-break: not applied. The bots return a move only, not move scores. Variety comes from the "
      "random opening.")
    A("* Bot ↔ spec names: the 6×6 'normal' difficulty runs `RustHardBot6` (the router maps normal → Hard "
      "Rust logic), which matches the spec's `RustHardBot6 (Normal)`.")
    A("")

    # ---------------------------------------------------------------- centre rule handling
    A("## 7. Do the bots understand the centre rule?")
    A("")
    A(md_table(
        ["Bot", "Double turn after centre opening", "Centre blocked"],
        [["Python Medium / Hard (5×5)", "No: negamax assumes strict alternation",
          "First move only (`c3_blocked`). Whole-game block: the wrapper shows the centre as a neutral occupied "
          "cell ('X') that counts for neither side, so no phantom wins. Lines through it still score a little in "
          "the evaluation, equally for both seats."],
         ["RustHardBot7 (7×7)", "No: strict alternation", "No: ignores `c3_blocked` completely. Wrapper shows the "
          "centre as an opponent stone (Rust treats any other value as empty). The bot's own lines through the "
          "centre are correctly dead; the opponent's look one stone closer, so it slightly over-defends. "
          "Same bias for both seats."],
         ["RustDangerBot7 (7×7)", "No: strict alternation", "First move only; same wrapper as Hard for the rest"],
         ["RustHardBot6 / Machine God (6×6)", "n/a (no centre rule on 6×6)", "n/a"]]))
    A("")
    A("**Impact under the spec's design is nil for the double turn.** The double turn only happens at plies 2 "
      "and 3, after a centre move at ply 1. With K ≥ 2, ply 1 and ply 2 are random. The only double-turn move a "
      "bot makes is ply 3, where alternation really does resume next, so its assumption is correct. If the "
      "opening design changes so the bot chooses move 1, this becomes a real limitation: a bot under PEN would "
      "still open in the centre, because it does not know the penalty. No wrapper fix was needed or applied. "
      "The BLOCK view is a limitation to note in the report.")
    A("")

    # ---------------------------------------------------------------- spec vs code
    A("## 8. Differences between the spec and the game code (the code wins)")
    A("")
    diffs = [
        "**6×6 has a line win.** Spec table: 'Line win: none'. The code (`win_checker6.check_6_line`, LINE and "
        "DIAGONAL in `PATTERN_NAMES_6`) awards **6 in a row** (horizontal, vertical, diagonal). Simulated as coded.",
        "**7×7 has 28 pattern orientations, not 30.** 6 shapes × 4 orientations = 24, plus 4 line orientations. "
        "5×5 matches the spec (20 designed: 16 shape orientations + 4 lines; 16 active: 3 of 4 shapes + lines). "
        "6×6 matches (24).",
        "**The chain win is checked only on a full board.** `resolve_full_board*` runs only when all N×N cells are "
        "filled. It looks for a *simple path* of 10 / 15 / 20 stones (DFS, 8 directions), not a connected group. "
        "If both players or neither have one, the game is a **draw**. There is no chain win mid-game.",
        "**Centre block is first-move-only in the live game, and only the client enforces it.** `c3Blocked` in "
        "`GameScreen.tsx` / mobile and `c3_blocked` in the bots apply only while `moves_played == 0`. The server "
        "engine never reads it (the room handler sets `engine.c3_blocked`, but `deploy()` ignores it). The "
        "spec's B5/B7-BLOCK ('blocked for the whole game') is therefore a **research-only rule**: the runner "
        "removes the centre from the legal moves, and when the other N×N−1 cells are full it calls the server's "
        "own `resolve_full_board*` (the engine only resolves at exactly N×N stones).",
        "**FREE vs PEN differ in only about 4% of games with K = 2** (2% on 7×7): see section 3.",
        "**K = 2 cannot reach 95% unique games at 2,500**: see section 4.",
        "**Real Mindbreaker differs from B7-BAN2.** Live, the bans remove patterns from **one side only** (the "
        "extra-turn token holder), and the centre opening is **switched off** for that game "
        "(`suppress_center_opening`). B7-BAN2 follows the spec instead: 2 random special shapes banned for "
        "**both** players, and the live centre penalty on. LINE / DIAGONAL can never be banned (server rule), so "
        "bans come from the 6 shapes.",
        "**The centre rule gives exactly 2 consecutive moves.** After a centre first move, `deploy()` passes the "
        "turn and sets `extra_turns = 2`. The opponent's next move decrements it without passing, and the "
        "following move passes the turn. Net effect: the opponent plays 2 stones in a row, as the spec says. "
        "No win check runs on that first move.",
        "**5×5 active patterns** come from `pick_match_patterns_5` (3 of the 4 special shapes plus LINE and "
        "DIAGONAL), drawn here from the game seed. 6×6 and 7×7 use all patterns.",
    ]
    for d in diffs:
        A(f"* {d}")
    A("")

    # ---------------------------------------------------------------- errors
    A("## 9. Errors and safety limits")
    A("")
    A(f"**Pilot ({len(df)} games, lower strength):**")
    A("")
    errs = df[df["result"].isin(["aborted", "bot_timeout", "error"])]
    if len(errs):
        for (cid, res), g in errs.groupby(["condition_id", "result"]):
            A(f"* {cid}: {len(g)} × {res} (plies {g.num_moves.min()}–{g.num_moves.max()})"
              + (f"; e.g. game {g.game_id.iloc[0]}: {g.x_error.iloc[0]}" if g.x_error.iloc[0] else ""))
    else:
        A("* None. No aborted games (limit: cells + 5 moves), no bot timeouts (limit: 5 s per move), "
          "no illegal moves or exceptions.")
    A("")
    if traw is not None:
        tto = traw[traw["result"].isin(["aborted", "bot_timeout", "error"])]
        t_workers = json.loads((timing_dir / "run_meta.json").read_text(encoding="utf-8"))["workers"]
        A(f"**Higher-strength timing sample ({len(traw)} games, {t_workers} workers):** "
          + ("none." if not len(tto) else f"{len(tto)} games stopped early."))
        A("")
        for (cid, res), g in tto.groupby(["condition_id", "result"]):
            moves = ", ".join(f"game {int(r.game_id)} on move {int(r.num_moves) + 1} ({r.x_max_move_ms / 1000:.1f} s)"
                              for r in g.sort_values("game_id").itertuples())
            A(f"* {cid} ({g.strength.iloc[0]}): {len(g)} × {res}: {moves}")
        if len(tto):
            A("")
            twins = []
            for b in (5, 7):
                f_, p_ = tto[tto.condition_id == f"B{b}-FREE"], tto[tto.condition_id == f"B{b}-PEN"]
                for r in f_.itertuples():
                    m = p_[(p_.game_id == r.game_id) & (p_.move_sequence == r.move_sequence)]
                    if len(m):
                        twins.append(f"B{b}-FREE and B{b}-PEN game {int(r.game_id)}")
            A("The timed-out move is not played; the game stops and is recorded as `bot_timeout`."
              + (" With paired seeds a FREE game and the PEN game with the same number are the same game unless "
                 "the first move is the centre, so " + " and ".join(twins) + " are one game counted twice."
                 if twins else ""))
        if len(tto) and replay and replay["games"]:
            A("")
            A(f"Each of these games was replayed alone in one process, with the same seed and the same frozen "
              f"calibration and a {replay['move_time_limit_s']:.0f} s limit (`python -m sim.replay_timeouts "
              f"{rel(timing_dir)}`, output in `timeout_replay.json` there):")
            A("")
            A(md_table(["Condition", "Game", f"Slowest move, {t_workers} workers", "Slowest move, alone", "Ratio",
                        "Replay result", "Replay plies", "Same moves up to the stop"],
                       [[g["condition_id"], g["game_id"], f"{g['original_max_move_s']:.2f} s",
                         f"{g['replay_max_move_s']:.2f} s",
                         f"{g['original_max_move_s'] / g['replay_max_move_s']:.1f}×",
                         f"{g['replay_result']} ({g['replay_win_type'] or '-'})", g["replay_plies"],
                         "yes" if g["same_moves_until_original_stop"] else "**no**"]
                        for g in replay["games"]]))
            A("")
            lo_r = min(g["replay_max_move_s"] for g in replay["games"])
            hi_r = max(g["replay_max_move_s"] for g in replay["games"])
            ratios = [g["original_max_move_s"] / g["replay_max_move_s"] for g in replay["games"]]
            A("What this shows:")
            A("")
            A("* **The timeouts come from CPU load, not from the games.** The virtual clock fixes the search work "
              "per move, but the 5 s limit is measured in real time. Alone, every one of these games repeats "
              f"the same moves and finishes normally, with its slowest move at {lo_r:.1f}–{hi_r:.1f} s. With "
              f"{t_workers} workers sharing the CPU, the same moves took {min(ratios):.1f}–{max(ratios):.1f}× "
              "longer in real time (most likely lower all-core clocks, plus this laptop chip's mix of "
              "full-speed and compact cores). So which games trip the limit depends on machine load. That "
              "breaks 'same seed, same result' for exactly these games.")
            A(f"* **Dropping them would bias the sample.** They are the longest searches in the sample: here "
              f"{int((tto.strength == 'machine_god').sum())} of "
              f"{int((traw.strength == 'machine_god').sum())} Machine God games and "
              f"{int((tto.strength == 'danger').sum())} of {int((traw.strength == 'danger').sum())} Danger games. "
              "At 2,500 games per condition that could mean hundreds of excluded games, all from the "
              "hardest positions.")
            A(f"* Even alone, these moves took {lo_r:.1f}–{hi_r:.1f} s, more than production's 1.0 / 1.5 s "
              "budget. At a few expensive positions the calibrated work budget (lower quartile per stone count, "
              "section 6) gives the bot more search than production would get in real time on this laptop. "
              "This is the price of making the budget a fixed amount of work. Virtual-clock moves still match "
              "the real-clock bot at 97–100% of calibration positions (section 6).")
    A("")

    # ---------------------------------------------------------------- decisions
    A("## 10. Decisions needed before the full run")
    A("")
    A("1. **K = 4** for the full run (needed for ≥ 95% unique games; the spec's own fallback). Recommended.")
    A("2. **Opening design for the centre-rule question.** (a) Spec as written: random plies 1..K. FREE vs PEN "
      "then differ in only ~4% / 2% of games. (b) The bot plays ply 1 and the random plies come after it. The "
      "centre choice is then the bot's own, but the bots do not know the penalty exists (section 7), so under "
      "PEN they would open in the centre and take the penalty every time. (c) Keep (a) and add a "
      "'forced-centre-opening' analysis of FREE vs PEN on only the games whose first move is the centre.")
    A("3. **BLOCK semantics.** Whole-game block (spec; done here) vs the live first-move-only block. "
      "First-move-only would be the same as FREE whenever the random first move is not the centre.")
    A("4. **Run size / time** (section 5). The run can be split by board and resumed at any time.")
    A("5. **Bot strength = calibrated work budget.** Each bot gets the search work this laptop did in its "
      "production time budget at calibration time. That is reproducible, but it is not literally what the "
      "production server does in 1 s (different CPU), and laptop speed drifted 20–40% between calibrations. "
      "Accept the frozen v2 calibration for the full run, or re-calibrate once on a cool, idle machine just "
      "before starting.")
    if traw is not None and (traw.result == "bot_timeout").any():
        A("6. **The 5 s move limit with virtual clocks** (section 9). (a) Spec as written: 5 s of real time. "
          "Some higher-strength games (Machine God most often) end as `bot_timeout` and are excluded, and "
          "which ones depends on load, so a re-run can differ in exactly those games. (b) **Recommended:** "
          "measure the 5 s on the bot's own virtual clock, where a bot on its 1.0 / 1.5 s production budget "
          "can never reach it. Keep a 60 s real-time guard that records a truly stuck bot as `error`. No games "
          "are lost and every result is reproducible. REPORT.md would state this as a deviation from the "
          "spec's wording. (c) Keep 5 s of real time but run fewer workers: fewer timeouts, about twice the "
          "wall time, still load-dependent.")
    A("")
    A("## 11. Reproduce this pilot")
    A("")
    A("```powershell")
    A("cd research")
    A("py -3.11 -m venv .venv; .venv\\Scripts\\python.exe -m pip install -r requirements.txt")
    A(".venv\\Scripts\\python.exe -m pytest                       # section 11 tests")
    A(".venv\\Scripts\\python.exe -m sim.runner pilot --k " + str(k) + " --workers " + str(workers))
    if k4_dir is not None:
        A(f".venv\\Scripts\\python.exe -m sim.runner pilot --k 4 --workers {workers} --tag k4")
    if timing_dir is not None:
        A(f".venv\\Scripts\\python.exe -m sim.runner timing --games {int(tdf.games.iloc[0])} --strength higher "
          f"--k {t_k} --workers {workers} --tag timing")
        if replay is not None:
            A(f".venv\\Scripts\\python.exe -m sim.replay_timeouts {rel(timing_dir)}")
    A(f".venv\\Scripts\\python.exe -m sim.pilot_report {rel(pilot_dir)}"
      + (f" --k4 {rel(k4_dir)}" if k4_dir is not None else "")
      + (f" --timing {rel(timing_dir)}" if timing_dir is not None else ""))
    A("```")
    A("")
    A("Each run freezes the clock calibration it used in its `run_meta.json`. `sim/calibration.json` comes from "
      "`python -m sim.calibrate`; re-calibrating on another day gives somewhat different rates, because laptop "
      "speed drifts with temperature (successive calibrations here differed by 20–40%). With the same "
      "calibration, the same committed engine DLL and Python 3.11, re-running a seed reproduces the game move "
      "for move, independent of load (tested in `sim/tests/test_determinism.py`). The 5 s move limit is the "
      "only wall-clock element: under parallel load it flags slow moves as `bot_timeout`, and which moves "
      "are slow depends on load (section 9).")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pilot_dir")
    ap.add_argument("--timing", default=None)
    ap.add_argument("--k4", default=None)
    ap.add_argument("--out", default=str(RESULTS_DIR / "pilot" / "pilot_report.md"))
    args = ap.parse_args(argv)
    text = build(Path(args.pilot_dir).resolve(), Path(args.timing).resolve() if args.timing else None,
                 Path(args.k4).resolve() if args.k4 else None)
    Path(args.out).write_text(text, encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
