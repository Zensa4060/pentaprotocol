"""Write results/REPORT.md (spec section 10) from a full run and its analysis.

Usage:  python -m sim.report results/raw/run_<stamp> [--out-root results]

Run ``python -m sim.analyze`` on the same run first (with --ksens for the K check): this
reads <out-root>/summary/summary_table.csv, stats_tests.csv and source.json and links the
figures.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

from .analyze import (FAM_50, FAM_50H, FAM_BAN, FAM_BLOCK, FAM_CHI, FAM_DEC, FAM_HALF, FAM_K, FAM_MAIN,
                      FAM_STRENGTH, FAM_SUBSET, K_CHECK)
from . import footprint
from .conditions import CONDITIONS, DISPLAY_ORDER, in_subset
from .paths import RESEARCH_DIR, RESULTS_DIR

PILOT_REPORT = "pilot/pilot_report.md"


def pct(x, d=1):
    return "n/a" if x != x else f"{100 * x:.{d}f}%"


def ci(lo, hi, d=1):
    return "" if lo != lo else f"[{100 * lo:.{d}f}, {100 * hi:.{d}f}]"


def fp(p):
    """p-value for text: never prints 0."""
    if p != p:
        return "n/a"
    if p < 1e-4:
        return "< 0.0001"
    return f"{p:.4f}" if p < 0.01 else f"{p:.3f}"


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def _log() -> str:
    path = RESULTS_DIR / "run_log.txt"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def run_times(run_name: str) -> tuple[str, str, float]:
    """(first start, last finish, minutes of running) from results/run_log.txt: every session
    ends with a "finished N games in X min" or "stopped after N of M games in X min" line."""
    log = _log()
    name = re.escape(run_name)
    starts = re.findall(rf"\[(\S+)\] {name}: \d+ tasks", log)
    ends = re.findall(rf"\[(\S+)\] {name}: (?:finished \d+|stopped after \d+ of \d+) games in ([\d.]+) min", log)
    minutes = sum(float(m) for _t, m in ends)
    return (starts[0] if starts else "?", ends[-1][0] if ends else "?", minutes)


def priority_note(run_name: str) -> str:
    got = re.findall(rf"\[(\S+)\] {re.escape(run_name)}: priority (\w+)", _log())
    if not got:
        return "normal (not set)"
    levels = sorted({lv for _t, lv in got})
    return (f"{' / '.join(levels).replace('_', ' ')} for the main process and the workers, from {got[0][0]} "
            "(earlier sessions: normal). Priority changes only the speed, not the games (virtual clocks).")


def energy_note(run_name: str, carbon_dir: Path, total_minutes: float) -> str:
    rows = footprint.read_emissions(carbon_dir, run_name)
    if not len(rows):
        return "not tracked"
    kg, kwh, hours = rows.emissions.sum(), rows.energy_consumed.sum(), rows.duration.sum() / 3600
    r = rows.iloc[-1]
    untracked = total_minutes / 60 - hours
    return (f"{kg:.3f} kg CO2eq, {kwh:.3f} kWh (CPU {rows.cpu_energy.sum():.3f}, GPU {rows.gpu_energy.sum():.3f}, "
            f"RAM {rows.ram_energy.sum():.3f}) over {hours:.1f} h in {len(rows)} tracked session(s). CodeCarbon "
            f"{r.codecarbon_version} offline tracker, {r.tracking_mode} mode (whole machine: {r.cpu_model}, "
            f"{r.gpu_model}), grid carbon intensity for {r.country_name} ({r.country_iso_code}); on this laptop it "
            "read the CPU from the Windows energy meter, the GPU through NVML and estimated RAM. Rows: "
            f"`results/carbon/emissions.csv`, project `{run_name}`"
            + (f". About {untracked:.1f} h of earlier running, before tracking was added, is not included"
               if untracked > 0.05 else ""))



def sig(p_holm) -> str:
    return "significant" if p_holm == p_holm and p_holm < 0.05 else "not significant"


def build(run_dir: Path, out_root: Path, carbon_dir: Path | None = None) -> str:
    carbon_dir = carbon_dir or RESULTS_DIR / "carbon"
    meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    summ = pd.read_csv(out_root / "summary" / "summary_table.csv")
    tests = pd.read_csv(out_root / "summary" / "stats_tests.csv", keep_default_na=False,
                        na_values=[""])
    def rel(p):
        p = Path(p).resolve()
        return p.relative_to(RESEARCH_DIR).as_posix() if p.is_relative_to(RESEARCH_DIR) else p.as_posix()

    rr = lambda p: Path(p).resolve().relative_to(out_root).as_posix()  # noqa: E731
    start, end, minutes = run_times(run_dir.name)
    calib = meta["calibration"]
    mach = meta["machine"]
    lim = meta.get("move_limit", {"virtual_s": 5.0, "real_guard_s": 60.0})
    src = json.loads((out_root / "summary" / "source.json").read_text(encoding="utf-8"))
    n_total, n_valid = int(summ.games_total.sum()), int(summ.games_valid.sum())
    excl = summ[["aborted", "bot_timeout", "error"]].sum()
    conds = [c for c in DISPLAY_ORDER if c in set(summ.condition_id)]
    subset_ids = set(summ.loc[summ.seeds == "centre-first only", "condition_id"])
    history = meta.get("design_history", [])

    def seeds_of(cid):
        from .conditions import game_seed
        return [game_seed(CONDITIONS[cid].board, i, meta["master_seed"]) for i in range(meta["games"])]

    ks_dir = src.get("ksens_dir")
    ks_meta = (json.loads((Path(ks_dir) / "run_meta.json").read_text(encoding="utf-8"))
               if ks_dir and (Path(ks_dir) / "run_meta.json").exists() else None)

    def T(family, a=None, b=None, level=None):
        q = tests[tests.family == family]
        if a is not None:
            q = q[q.condition_a == a]
        if b is not None:
            q = q[q.condition_b == b]
        if level is not None:
            q = q[q.level == level]
        return q.iloc[0] if len(q) else None

    def S(cid, level):
        q = summ[(summ.condition_id == cid) & (summ.level == level)]
        return q.iloc[0] if len(q) else None

    L: list[str] = []
    A = L.append
    A("# PentaProtocol first-player advantage: bot simulation report")
    A("")
    if src.get("complete") is False:
        A(f"> **Interim report.** {src['games_done']:,} of {src['games_planned']:,} planned games are in the "
          "results and the run is still going. Every number below will change; do not quote it.")
        A("")
    A(f"Run `{rel(run_dir)}`, {n_total:,} games used ({n_valid:,} valid)"
      + (f", plus {src['ksens_games']:,} games in the K-sensitivity run `{rel(ks_dir)}`" if ks_dir else "")
      + ". Research code only: no production code, server, API route or database was used or changed. All "
      "games ran in-process on the server's own rule engine (`GameEngine`) with the production bots.")
    A("")
    A("**Research question:** do PentaProtocol's centre rule and breaker rules reduce first-player advantage? "
      "Here: does the first player (P1) win less often under the centre penalty (PEN), the blocked centre "
      "(BLOCK) or two banned patterns (BAN2) than with no centre rule (FREE)? The main centre-penalty test "
      "compares games whose first move is forced to the centre, with and without the penalty (PEN-C vs FREE-C).")
    A("")

    # ------------------------------------------------------------------ 1 setup
    A("## 1. Setup")
    A("")
    pk = mach.get("packages", {})
    try:
        import matplotlib
        mpl = matplotlib.__version__
    except Exception:  # pragma: no cover
        mpl = "?"
    A(md_table(["Item", "Value"], [
        ["Machine", f"{mach.get('processor', '?')}, {mach.get('cpu_count', '?')} logical CPUs, "
                    f"{mach.get('platform', '?')}"],
        ["Software", f"Python {mach.get('python', '?')}; numpy {pk.get('numpy', '?')}, pandas {pk.get('pandas', '?')}, "
                     f"scipy {pk.get('scipy', '?')}, statsmodels {pk.get('statsmodels', '?')}, matplotlib {mpl}"],
        ["Code version", f"git `{meta['git_commit'][:10]}` at the start"
                         + "".join(f", `{h['git_commit'][:10]}` from the design {h['design']} amendment"
                                   for h in history if h.get("git_commit"))
                         + " (branch research/first-player-sim)"],
        ["6×6 / 7×7 engine", f"{meta['engine_6x6_7x7']}, sha256 `{meta['dll_sha256'][:16]}…` "
                             "(committed release build of `backend/rust_engine`, imported in-process)"],
        ["5×5 engine", "Python `BotEngine` (`backend/app/routers/bot.py`)"],
        ["Games", f"{meta['games']:,} per condition per strength (game numbers 0–{meta['games'] - 1}); "
                  f"{len(conds) - len(subset_ids)} conditions × 2 strengths, plus "
                  + ", ".join(sorted(subset_ids)) + " on the centre-first seeds only (section 2)"],
        ["Random opening", f"K = {meta['k']} random moves (seeded), then the bots play; in the -C conditions "
                           "move 1 is the centre and the K random moves are moves 2 to K + 1. Paired seeds "
                           f"across conditions and strengths (master seed {meta['master_seed']})"],
        ["Design", f"version {meta.get('design_version', 'v1')}"
                   + (f", amended {history[-1]['at']} after {sum(history[-1]['finished_games_at_amend'].values()):,} "
                      "games (finished games kept; history in `run_meta.json`)" if history else "")],
        ["K check", (f"K = {ks_meta['k']}, {ks_meta['games']:,} games each of " + ", ".join(ks_meta['conditions'])
                     + f" at the lower strength (`{rel(ks_dir)}`), paired with the main run's K = {meta['k']} "
                     "games with the same numbers; calibration "
                     + ("identical to the main run's" if ks_meta.get("calibration") == calib
                        else "**different from the main run's**")) if ks_meta else "not run"],
        ["Clock", f"virtual clock, calibration v{calib.get('version', 1)} frozen in `run_meta.json` "
                  "(per-stone-count work budgets; see pilot report section 6)"],
        ["Move limits", f"{lim['virtual_s']:g} s per move on the bot's virtual clock → `bot_timeout`; "
                        f"{lim['real_guard_s']:g} s real-time guard → `error`; max moves = cells + 5 → `aborted`"],
        ["Run time", f"{start} to {end}, {minutes / 60:.1f} h of running, {meta['workers']} worker processes"],
        ["CPU priority", priority_note(run_dir.name)],
        ["Energy and CO2", energy_note(run_dir.name, carbon_dir, minutes)
                           + (f"; K check: {energy_note(Path(ks_dir).name, carbon_dir, run_times(Path(ks_dir).name)[2])}"
                              if ks_dir else "")],
        ["Excluded games", f"aborted {int(excl.aborted)}, bot_timeout {int(excl.bot_timeout)}, "
                           f"error {int(excl.error)}"],
    ]))
    A("")
    A("Bots (both seats always run the same bot; only the move order differs):")
    A("")
    bots = summ.drop_duplicates(["condition_id", "strength"])[["board", "strength", "level", "bot", "engine_used"]]
    bots = bots.drop_duplicates(["board", "strength"])
    A(md_table(["Board", "Strength", "Level", "Production bot", "Engine"],
               [[r.board, r.strength, r.level, r.bot, r.engine_used] for r in bots.itertuples()]))
    A("")
    A("Conditions:")
    A("")
    A(md_table(["ID", "Description", "Seeds used"],
               [[c, CONDITIONS[c].description,
                 "centre-first only (random move 1 = centre)" if c in subset_ids else "all"] for c in conds]))
    A("")
    A(f"The pilot, timing checks and calibration are described in [`{PILOT_REPORT}`]({PILOT_REPORT}).")
    A("")

    # ------------------------------------------------------------------ 2 differences
    A("## 2. Differences between the spec and the game code, and decisions taken")
    A("")
    A("Where the spec and the code differ, the simulation follows the code (details in the pilot report, "
      "section 8):")
    A("")
    for d in [
        "**6×6 has a line win** (6 in a row: horizontal, vertical, diagonal). The spec says none.",
        "**7×7 has 28 pattern orientations, not 30** (6 shapes × 4 + 4 line orientations).",
        "**The chain win is checked only on a full board**: a simple path of 10 / 15 / 20 stones once all "
        "cells are filled. Both players or neither having one is a draw. There is no mid-game chain win.",
        "**The live centre block applies to the first move only and only the client enforces it.** "
        "B5/B7-BLOCK (centre blocked for the whole game) is therefore a research-only rule. The runner removes "
        "the centre from the legal moves, and when the other N×N−1 cells are full it applies the server's own "
        "full-board resolution.",
        "**The live Mindbreaker breaker bans patterns for one side only and turns the centre rule off.** "
        "B7-BAN2 follows the spec instead: 2 random special shapes banned for both players, centre penalty "
        "on. Its control is therefore B7-PEN.",
        "**The centre penalty gives exactly 2 consecutive opponent moves** after a centre first move, as "
        "the spec says.",
    ]:
        A(f"* {d}")
    A("")
    A("Decisions approved after the pilot:")
    A("")
    for d in [
        f"**K = {meta['k']}** random opening plies (K = 2 cannot give 95% unique games at 2,500 games).",
        "**Opening design as in the spec** (random moves 1..K) for FREE, BLOCK, BAN2 and 6×6.",
        "**Whole-game centre block** for BLOCK (the spec's definition).",
        "**Frozen v2 calibration**: each bot gets a fixed amount of search work per move, calibrated to its "
        "production time budget on this machine.",
        f"**Per-move limit on the bot's virtual clock** ({lim['virtual_s']:g} s), with a "
        f"{lim['real_guard_s']:g} s real-time guard. The spec's limit is in real time. In the pilot, the real-time "
        "limit flagged games because of CPU load, not because of the games (pilot report section 9), so it "
        "would make results depend on machine load.",
    ]:
        A(f"* {d}")
    A("")
    A("Design change during the full run (design v2):")
    A("")
    for d in [
        "With random openings the first move is the centre in only about 1/25 (5×5) or 1/49 (7×7) of games, "
        "and only those games can differ between FREE and PEN: with paired seeds every other PEN game is a "
        "move-for-move copy of its FREE game"
        + (" (checked on the games already played: "
           + ", ".join(f"{c['board']} {c['strength']} {c['identical']}/{c['pairs']}"
                       for c in src.get("pen_equals_free_check", [])) + " identical)"
           if src.get("pen_equals_free_check") else "") + ".",
        "**Forced-centre conditions B5/B7-FREE-C and B5/B7-PEN-C** were added: move 1 is always the centre "
        "(C3 / D4), the K random moves follow, then the bots play. Every PEN-C game triggers the penalty, so "
        "**PEN-C vs FREE-C is the main centre-penalty test**.",
        "**B5/B7-PEN run only on the seeds whose random first move is the centre** ("
        + "; ".join(f"{c}: {sum(in_subset('centre_first', CONDITIONS[c].board, s_) for s_ in seeds_of(c)):,} "
                    f"of {meta['games']:,} seeds per strength" for c in sorted(subset_ids))
        + "). On the other seeds PEN equals FREE, so these games give the spec-design comparison exactly; "
        "it is reported as a secondary result. PEN games on other seeds that were finished before the change "
        "are kept in the raw files but not used.",
        "**BAN2's control** (the live rules, centre penalty on) is \"B7-PEN*\": the FREE game on seeds whose "
        "random first move is not the centre and the PEN game on centre-first seeds, which is exactly the game "
        "a full B7-PEN run would have played.",
        "**K sensitivity**: B5-FREE and B6-BASE at the lower strength were also played with K = 2 ("
        + (f"{ks_meta['games']:,}" if ks_meta else "500") + " games each) and compared with the K = 4 games "
        "with the same numbers.",
        "Games finished before the change under unchanged conditions (FREE, BLOCK, BAN2, 6×6) were kept, not "
        "replayed; the code change does not alter them (replayed games matched move for move).",
    ]:
        A(f"* {d}")
    A("")

    # ------------------------------------------------------------------ 3 results
    A("## 3. Results")
    A("")
    A("Rates are over valid games (P1 win, P2 win or draw), with 95% Wilson intervals. *P1 share* is P1's "
      "share of the decisive games (draws removed). Full table: "
      f"[`{rr(out_root / 'summary' / 'summary_table.csv')}`](summary/summary_table.csv).")
    A("")
    rows = []
    for r in summ.itertuples():
        bad = r.aborted + r.bot_timeout + r.error
        name = r.condition_id + (" (centre-first seeds)" if r.seeds == "centre-first only"
                                 else " (live rules, reconstructed)" if r.condition_id.endswith("*") else "")
        rows.append([name, r.strength, f"{r.games_valid:,}" + (f" ({bad} excl.)" if bad else ""),
                     f"{pct(r.p1_rate)} {ci(r.p1_ci_lo, r.p1_ci_hi)}", f"{pct(r.p2_rate)} {ci(r.p2_ci_lo, r.p2_ci_hi)}",
                     f"{pct(r.draw_rate)} {ci(r.draw_ci_lo, r.draw_ci_hi)}",
                     f"{pct(r.p1_share_decisive)} {ci(r.p1_share_ci_lo, r.p1_share_ci_hi)}",
                     f"{r.wins_pattern} / {r.wins_line} / {r.wins_chain}", f"{r.mean_moves:.1f}"])
    A(md_table(["Condition", "Strength", "Valid games", "P1 win", "P2 win", "Draw", "P1 share of decisive",
                "Wins by pattern / line / chain", "Mean moves"], rows))
    A("")
    main_rows = summ[summ.seeds == "all"]
    forced = summ[summ.condition_id.map(lambda c: c in CONDITIONS and CONDITIONS[c].forced_centre)]
    pen_c = forced[forced.condition_id.str.endswith("PEN-C")]
    free_c = forced[forced.condition_id.str.endswith("FREE-C")]
    sub_rows = summ[summ.seeds == "centre-first only"]
    ban = summ[summ.condition_id == "B7-BAN2"]

    def check(ok):
        return "checked" if ok else "**not in every case: check**"

    checks = [
        f"unique move sequences {main_rows.unique_games_pct.min():.1f}–{main_rows.unique_games_pct.max():.1f}% "
        "per condition",
        "random first move in the centre (FREE): " + ", ".join(
            f"{r.condition_id} {r.strength} {r.centre_first_games}"
            for r in summ[summ.condition_id.isin(["B5-FREE", "B7-FREE"])].itertuples()),
    ]
    if len(forced):
        checks.append("every -C game opened in the centre ("
                      + check((forced.centre_first_games == forced.games_total).all()) + ")")
        checks.append("every PEN-C game had the double turn and no FREE-C game did ("
                      + check((pen_c.double_turn_games == pen_c.games_total).all()
                              and (free_c.double_turn_games == 0).all()) + ")")
    if len(sub_rows):
        checks.append("every centre-first PEN game opened in the centre with the double turn ("
                      + check((sub_rows.centre_first_games == sub_rows.games_total).all()
                              and (sub_rows.double_turn_games == sub_rows.games_total).all()) + ")")
    if len(ban):
        checks.append("in B7-BAN2 (penalty on) every centre-first game had the double turn ("
                      + check((ban.double_turn_games == ban.centre_first_games).all()) + ")")
    checks.append("opening draws that hit the blocked centre and took the next seeded cell: " + ", ".join(
        f"{r.condition_id} {r.strength} {r.opening_redraws}"
        for r in summ[summ.condition_id.str.endswith("BLOCK")].itertuples()))
    A("Opening checks: " + "; ".join(checks) + ".")
    A("")

    # ------------------------------------------------------------------ 4 tests
    A("## 4. Statistical tests")
    A("")
    A(f"{len(tests)} tests, Holm-corrected as one family (raw and corrected p-values shown). A result is called "
      "significant when the Holm-corrected p < 0.05. *MDE (80%)*: the smallest true difference the test would "
      "detect with 80% power at two-sided α = 0.05 (unadjusted) with this n (percentage points, or Cramér's V "
      "for chi-square tests). Full table: [`summary/stats_tests.csv`](summary/stats_tests.csv).")
    A("")

    def test_rows(q, show_b=True):
        out = []
        for t in q.itertuples():
            comp = t.condition_a + (f" vs {t.condition_b}" if show_b and isinstance(t.condition_b, str)
                                    and t.condition_b else "")
            eff = (f"{t.effect:+.1f} [{t.effect_ci_lo:+.1f}, {t.effect_ci_hi:+.1f}]"
                   if t.effect_ci_lo == t.effect_ci_lo else (f"{t.effect:.3f}" if t.effect == t.effect else ""))
            mde = "" if t.mde_80 != t.mde_80 else (f"{t.mde_80:.1f}" if t.mde_unit == "pp" else f"{t.mde_80:.3f}")
            out.append([t.test_id, comp, t.strength, int(t.n), eff, mde, fp(t.p_raw), fp(t.p_holm),
                        "yes" if t.p_holm < 0.05 else "no"])
        return out

    hdr = ["Test", "Comparison", "Strength", "n", "Effect [95% CI]", "MDE (80%)", "p (raw)", "p (Holm)",
           "Significant"]
    sections = [
        ("4.1 P1 against 50%, draws excluded (exact binomial)",
         "P1 wins out of decisive games. Effect: P1 share minus 50, in percentage points. The centre-first PEN "
         "subsets are not tested here.", FAM_50),
        ("4.2 P1 against 50%, draws counted as half (t-test on scores)",
         "Score 1 for a P1 win, 0.5 for a draw, 0 for a loss. Effect: mean score minus 0.5, in percentage points.",
         FAM_50H),
        ("4.3 Main test: centre penalty with move 1 forced to the centre (PEN-C minus FREE-C)",
         "Every game opens in the centre; with the penalty P2 then plays twice. Difference in P1 win rate, "
         "paired by game number (same opening cells), valid pairs only (exact McNemar test, Newcombe paired "
         "interval).", FAM_MAIN),
        ("4.3b Sensitivity: the same paired comparisons with draws counted as half",
         "Mean P1 score (win 1, draw 0.5, loss 0), A minus B, in percentage points; paired t-test on the "
         "per-pair score difference.", FAM_HALF),
        ("4.3c Sensitivity: the same paired comparisons with draws excluded",
         "P1's share of decisive games, A minus B, in percentage points; percentile CI and p from a paired "
         "bootstrap over game numbers.", FAM_DEC),
        ("4.4 Centre blocked for the whole game (BLOCK minus FREE)", "Paired as in 4.3.", FAM_BLOCK),
        ("4.5 Two banned patterns (BAN2 minus PEN*)",
         "B7-PEN* is the reconstructed live-rules control (section 2). Paired as in 4.3.", FAM_BAN),
        ("4.6 Secondary: centre penalty in the spec's opening design, centre-first seeds only (PEN minus FREE)",
         "Only the games whose random first move was the centre, the only games where PEN and FREE differ. "
         "Small samples: read the intervals.", FAM_SUBSET),
        ("4.7 Outcome distributions (chi-square)",
         "2 conditions × {P1 win, P2 win, draw}. Effect: Cramér's V. The test treats the samples as "
         "independent although they are paired by seed, which makes it conservative.", FAM_CHI),
        ("4.8 Strength effect (higher minus lower)",
         "Change in P1 win rate from the lower to the higher strength, paired by game number (same seed and "
         "opening; the games diverge after the opening).", FAM_STRENGTH),
        ("4.9 K sensitivity (K = 2 minus K = 4)",
         "Lower strength, the first games of the main run (K = 4) against the K = 2 run with the same game "
         "numbers: paired difference in P1 win rate, and a chi-square on the outcome distribution.", FAM_K),
    ]
    for title, note, fam in sections:
        q = tests[tests.family == fam]
        if not len(q):
            continue
        A(f"### {title}")
        A("")
        A(note)
        A("")
        A(md_table(hdr, test_rows(q)))
        A("")
    A("### Formulas")
    A("")
    for f_ in [
        "Wilson interval for k successes in n: $\\dfrac{\\hat p + \\frac{z^2}{2n} \\pm z\\sqrt{\\frac{\\hat p(1-\\hat p)}{n} "
        "+ \\frac{z^2}{4n^2}}}{1 + \\frac{z^2}{n}}$, with $\\hat p = k/n$ and $z = 1.96$.",
        "Binomial test: $p = P(|X - n/2| \\ge |k - n/2|)$ for $X \\sim \\mathrm{Bin}(n, 0.5)$, where $n$ is the "
        "number of decisive games and $k$ the number of P1 wins (`scipy.stats.binomtest`).",
        "Draws as half: score $s_i \\in \\{1, 0.5, 0\\}$; $t = (\\bar s - 0.5)/(s_d/\\sqrt n)$ with $n-1$ "
        "degrees of freedom; interval $\\bar s \\pm t_{0.975,n-1}\\, s_d/\\sqrt n$ (`scipy.stats.ttest_1samp`).",
        "Chi-square: $\\chi^2 = \\sum (O - E)^2/E$ on the conditions × outcomes table, "
        "$E = $ row total × column total / N; Cramér's $V = \\sqrt{\\chi^2 / (N (\\min(r, c) - 1))}$ "
        "(`scipy.stats.chi2_contingency`).",
        "Paired difference: with $b$ = pairs where only A's P1 won and $c$ = pairs where only B's P1 won, "
        "the difference is $(b - c)/n$; exact McNemar $p = 2\\,P(X \\le \\min(b, c))$, "
        "$X \\sim \\mathrm{Bin}(b + c, 0.5)$, capped at 1 (`statsmodels` `mcnemar(exact=True)`); interval: "
        "Newcombe (1998) hybrid score method 10, combining the two Wilson intervals with the correlation "
        "$\\hat\\phi$ (as in Fagerland, Lydersen & Laake, 2014).",
        "Holm: sort the $m$ raw p-values $p_{(1)} \\le \\dots \\le p_{(m)}$; "
        "$p^{Holm}_{(i)} = \\max_{j \\le i} \\min(1, (m - j + 1)\\, p_{(j)})$ "
        "(`statsmodels.stats.multitest.multipletests(method='holm')`).",
    ]:
        A(f"* {f_}")
    A("")

    # ------------------------------------------------------------------ 5 figures
    A("## 5. Figures")
    A("")
    for fname, cap in [
        ("fig1_p1_win_rate.png", "Figure 1. P1 share of decisive games (draws excluded, the primary measure) "
                                 "with 95% Wilson CI per condition, grouped by board, one panel per strength; "
                                 "hatched bars: move 1 forced to the centre; dashed line at 50% (no first-player "
                                 "advantage)."),
        ("fig2_win_types.png", "Figure 2. How games end: pattern, line or chain win, or draw, as a share of "
                               "valid games."),
        ("fig3_strength.png", "Figure 3. P1 win rate (draws count as non-wins, as in the paired strength "
                              "test) at the lower and higher strength, per condition."),
    ]:
        A(f"![{cap}](figures/{fname})")
        A("")
        A(f"*{cap}*")
        A("")

    # ------------------------------------------------------------------ 6 findings
    A("## 6. Findings")
    A("")
    A("Bot-vs-bot results with these bots and this opening design; they are not proof of what happens "
      "between human players or under perfect play.")
    A("")

    def vs50(r, t):
        if t is None or t.p_holm != t.p_holm:
            return "n/a"
        if t.p_holm < 0.05:
            return f"significantly {'above' if r.p1_share_decisive > 0.5 else 'below'} 50%"
        return "not significantly different from 50%"

    def base_sentence(cid, level):
        r = S(cid, level)
        if r is None:
            return ""
        t = T(FAM_50, a=cid, level=level)
        return (f"{r.strength}: P1 won {pct(r.p1_rate)} {ci(r.p1_ci_lo, r.p1_ci_hi)}, P2 {pct(r.p2_rate)}, "
                f"draws {pct(r.draw_rate)}. P1 took {pct(r.p1_share_decisive)} of decisive games, "
                f"{vs50(r, t)} (Holm p {fp(t.p_holm) if t is not None else 'n/a'})")

    def diff_sentence(fam, a, b, level, what):
        t = T(fam, a=a, b=b, level=level)
        if t is None:
            return ""
        if int(t.n) == 0 or t.effect != t.effect:
            return f"{what}: no games to compare"
        return (f"{what}: {t.effect:+.1f} pp [{t.effect_ci_lo:+.1f}, {t.effect_ci_hi:+.1f}], "
                f"{sig(t.p_holm)} (Holm p {fp(t.p_holm)}, n = {int(t.n)})")

    def effect_clause(fam, a, b, label):
        """Short summary over both strengths from the same tests."""
        got = {lv: T(fam, a=a, b=b, level=lv) for lv in ("lower", "higher")}
        got = {lv: t for lv, t in got.items() if t is not None and t.p_holm == t.p_holm}
        if not got:
            return ""
        sig_lv = {lv: t for lv, t in got.items() if t.p_holm < 0.05}
        if not sig_lv:
            return f"{label} made no significant difference to P1's win rate at either strength"
        parts = [f"{'lowered' if t.effect < 0 else 'raised'} it by {abs(t.effect):.1f} pp at the {lv} strength"
                 for lv, t in sig_lv.items()]
        rest = [lv for lv in got if lv not in sig_lv]
        return (f"{label} " + " and ".join(parts)
                + (f" (no significant difference at the {rest[0]} strength)" if rest else ""))

    def advantage_clause(cid, label):
        res = {}
        for lv in ("lower", "higher"):
            r, t = S(cid, lv), T(FAM_50, a=cid, level=lv)
            if r is not None and t is not None and t.p_holm == t.p_holm:
                res[lv] = ("P1" if r.p1_share_decisive > 0.5 else "P2") if t.p_holm < 0.05 else None
        if not res:
            return ""
        both = "both strengths" if len(res) == 2 else f"the {next(iter(res))} strength"
        if all(v == "P1" for v in res.values()):
            return f"{label}, P1 wins significantly more decisive games than P2 at {both}"
        if all(v == "P2" for v in res.values()):
            return f"{label}, P2 wins significantly more decisive games than P1 at {both}"
        if all(v is None for v in res.values()):
            return f"{label}, there is no significant first-player advantage at " + (
                "either strength" if len(res) == 2 else f"the {next(iter(res))} strength")
        bits = [f"{'no significant first-player advantage' if v is None else ('a significant advantage for ' + v)}"
                f" at the {lv} strength" for lv, v in res.items()]
        return f"{label}, there is " + " and ".join(bits)

    for board in (5, 6, 7):
        base = "B6-BASE" if board == 6 else f"B{board}-FREE"
        short = [advantage_clause(base, "with no centre rule" if board != 6 else "on 6×6 (no centre cell)")]
        if board != 6:
            short.append(advantage_clause(f"B{board}-FREE-C", "with move 1 forced to the centre and no penalty"))
            short.append(effect_clause(FAM_MAIN, f"B{board}-PEN-C", f"B{board}-FREE-C",
                                       "after a centre opening, the penalty (main test)"))
            short.append(effect_clause(FAM_SUBSET, f"B{board}-PEN", f"B{board}-FREE",
                                       "on the centre-first seeds of the spec design, the penalty"))
            short.append(effect_clause(FAM_BLOCK, f"B{board}-BLOCK", f"B{board}-FREE", "blocking the centre"))
        if board == 7:
            short.append(effect_clause(FAM_BAN, "B7-BAN2", "B7-PEN*", "banning 2 patterns"))
        short = [x for x in short if x]
        A(f"**{board}×{board}.** In short: " + "; ".join(short) + ".")
        A("")
        lines = []
        for level in ("lower", "higher"):
            if board == 6:
                lines.append("B6-BASE at " + base_sentence("B6-BASE", level) + ".")
                continue
            parts = [f"B{board}-FREE at " + base_sentence(f"B{board}-FREE", level) + "."]
            if S(f"B{board}-FREE-C", level) is not None:
                parts.append(f"B{board}-FREE-C at " + base_sentence(f"B{board}-FREE-C", level) + ".")
            parts.append(diff_sentence(FAM_MAIN, f"B{board}-PEN-C", f"B{board}-FREE-C", level,
                                       "Centre penalty after a forced centre opening, PEN-C minus FREE-C") + ".")
            parts.append(diff_sentence(FAM_SUBSET, f"B{board}-PEN", f"B{board}-FREE", level,
                                       "Secondary, centre-first seeds of the spec design, PEN minus FREE") + ".")
            parts.append(diff_sentence(FAM_BLOCK, f"B{board}-BLOCK", f"B{board}-FREE", level,
                                       "Centre blocked, BLOCK minus FREE") + ".")
            if board == 7:
                parts.append(diff_sentence(FAM_BAN, "B7-BAN2", "B7-PEN*", level,
                                           "Two banned patterns, BAN2 minus PEN*") + ".")
            lines.append(" ".join(p for p in parts if p != "."))
        eff = []
        for cid in [c for c in conds if CONDITIONS[c].board == board and c not in subset_ids]:
            t = T(FAM_STRENGTH, a=cid)
            if t is not None and t.effect == t.effect:
                eff.append(f"{cid} {t.effect:+.1f} pp [{t.effect_ci_lo:+.1f}, {t.effect_ci_hi:+.1f}] "
                           f"({sig(t.p_holm)})")
        if eff:
            lines.append("Strength effect (higher minus lower P1 win rate): " + "; ".join(eff) + ".")
        ends = []
        for level in ("lower", "higher"):
            r = S(base, level)
            if r is not None and r.games_valid:
                n = r.games_valid
                ends.append(f"{r.strength} {100 * r.wins_pattern / n:.0f}% / {100 * r.wins_line / n:.0f}% / "
                            f"{100 * r.wins_chain / n:.0f}% / {100 * r.draws / n:.0f}%")
        if ends:
            lines.append(f"How {base} games end (pattern / line / chain win / draw, share of valid games): "
                         + "; ".join(ends) + ".")
        for line in lines:
            A(f"* {line}")
        A("")

    kq = tests[(tests.family == FAM_K) & tests.effect_unit.astype(str).str.startswith("pp")]
    if len(kq):
        bits = []
        for cid in K_CHECK:
            t = T(FAM_K, a=f"{cid} K=2", b=f"{cid} K=4")
            if t is not None:
                bits.append(f"{cid} ({t.strength}) {t.effect:+.1f} pp [{t.effect_ci_lo:+.1f}, {t.effect_ci_hi:+.1f}], "
                            f"{sig(t.p_holm)} (Holm p {fp(t.p_holm)}, n = {int(t.n)})")
        A("**K sensitivity.** P1 win rate with K = 2 minus K = 4 random opening moves: " + "; ".join(bits) + ".")
        A("")
    else:
        A("**K sensitivity.** Not analysed (run `sim.analyze` with `--ksens`).")
        A("")

    # ------------------------------------------------------------------ 7 limitations
    A("## 7. Limitations")
    A("")
    lim7 = [
        "**The bots are not perfect players**, and both seats use the same bot. The results describe these "
        "bots at these strengths, not optimal play or human play.",
        "**The bots do not model the centre rule's double turn**: their search assumes strict alternation. "
        "This has no effect here: the two penalty moves are opening moves (random), and the bots only start "
        "once strict alternation has resumed.",
        "**A forced centre opening is not a choice.** In live play P1 decides whether to open in the centre. "
        "PEN-C vs FREE-C measures what the penalty does to a centre opening, not how often players would "
        "open there or whether opening elsewhere is better. In the spec's own design (random first move) "
        "the penalty applies in only ~4% (5×5) / ~2% (7×7) of games; that comparison (section 4.6) is small.",
        f"**Random opening moves are not human openings.** With K = {meta['k']}, the first {meta['k']} moves "
        "(after the forced centre in the -C conditions) are uniformly random, which shapes absolute win "
        "rates. The paired design keeps the comparisons between conditions fair. The K check covers only "
        "B5-FREE and B6-BASE at the lower strength"
        + (f", {ks_meta['games']:,} games each." if ks_meta else "."),
        "**Blocked-centre view for the Rust bots**: they cannot represent a neutral blocked cell, so the "
        "wrapper shows the centre as an opponent stone. The bot's own lines through it are correctly dead; "
        "the opponent's look one stone stronger, so the bot slightly over-defends. The bias is the same for "
        "both seats. Python 5×5 bots see a neutral cell.",
        "**BLOCK end-of-game rule is a research extension**: with the centre blocked the board can never "
        "reach N×N stones, so the server's full-board chain resolution is applied at N×N−1 stones.",
        "**B7-BAN2 is symmetric** (both players lose the same 2 shapes), unlike the live Mindbreaker breaker.",
        "**Bot strength is a calibrated amount of search work**, matched to each bot's production time "
        "budget on this laptop at calibration time, not the production server's CPU. It is reproducible, "
        "but a different calibration (laptop speed drifted 20–40% between calibrations) would give "
        "somewhat stronger or weaker bots.",
        "**Paired data**: games with the same number share the seed and opening across conditions and "
        "strengths. The paired tests use this; the chi-square tests ignore it and are conservative.",
        "**The design changed during the full run** (section 2). Games already finished under unchanged "
        "conditions were kept; the same code, seeds and frozen calibration produce them again move for move.",
        f"**Excluded games**: aborted {int(excl.aborted)}, bot_timeout {int(excl.bot_timeout)}, "
        f"error {int(excl.error)} of {n_total:,}.",
        "One machine and one engine build (prebuilt Rust DLL, sha256 above); the Rust crate could not be "
        "rebuilt here (no toolchain).",
    ]
    for x in lim7:
        A(f"* {x}")
    A("")

    # ------------------------------------------------------------------ 8 reproduce
    A("## 8. Reproduce")
    A("")
    A("```powershell")
    A("cd research")
    A("py -3.11 -m venv .venv; .venv\Scripts\python.exe -m pip install -r requirements.txt")
    A(".venv\Scripts\python.exe -m pytest                                   # spec section 11 tests")
    A(f".venv\Scripts\python.exe -m sim.runner full --k {meta['k']} --workers {meta['workers']}"
      "        # new folder results/raw/run_<stamp>")
    if history:
        A(f".venv\Scripts\python.exe -m sim.plans amend {rel(run_dir)} --design {meta['design_version']}"
          "   # switch the plan (this run started as v1)")
    A(f".venv\Scripts\python.exe -m sim.runner full --resume {rel(run_dir)}   # continue an interrupted run")
    if ks_meta:
        A(f".venv\Scripts\python.exe -m sim.runner full --games {ks_meta['games']} --k {ks_meta['k']} "
          f"--conditions {','.join(ks_meta['conditions'])} --strength lower --tag ksens_k{ks_meta['k']} "
          f"--calibration-from {rel(run_dir)}")
    A(f".venv\Scripts\python.exe -m sim.analyze {rel(run_dir)}" + (f" --ksens {rel(ks_dir)}" if ks_dir else ""))
    A(f".venv\Scripts\python.exe -m sim.report {rel(run_dir)}")
    A("```")
    A("")
    A("The runner uses `sim/calibration.json` (committed, version 2) and freezes it into the run's "
      "`run_meta.json`. With the same calibration, engine DLL and Python version, each game is reproduced "
      "move for move, independent of CPU load (`sim/tests/test_determinism.py`). Re-running "
      "`python -m sim.calibrate` gives somewhat different rates on another day, and so somewhat different "
      "games. Analysis and report only read the run's CSVs.")
    A("")
    return "\n".join(L)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--out-root", default=str(RESULTS_DIR))
    args = ap.parse_args(argv)
    out_root = Path(args.out_root).resolve()
    text = build(Path(args.run_dir).resolve(), out_root)
    (out_root / "REPORT.md").write_text(text, encoding="utf-8")
    print(f"wrote {out_root / 'REPORT.md'}")


if __name__ == "__main__":
    main()
