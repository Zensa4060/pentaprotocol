"""Spec section 8 statistics and section 9 figures for one full run (design v2).

Usage:  python -m sim.analyze results/raw/run_<stamp> [--ksens results/raw/run_<stamp>_ksens_k2]
                              [--out-root results]

Writes (derived files; the raw CSVs are only read):
  <out-root>/summary/summary_table.csv   one row per condition and strength
  <out-root>/summary/stats_tests.csv     every test, raw and Holm-corrected p-values
  <out-root>/figures/fig1_p1_win_rate.png, fig2_win_types.png, fig3_strength.png

Definitions (also written into REPORT.md):
* Valid game: result P1_win, P2_win or draw. aborted / bot_timeout / error games are
  excluded from every rate and counted separately.
* Rates (P1 win, P2 win, draw) are over valid games, with 95% Wilson intervals.
* Binomial test (draws excluded): P1 wins out of decisive games vs 50%, exact two-sided.
* Draws as half: game score 1 / 0.5 / 0 for P1; one-sample t-test of the mean score vs 0.5.
* Paired comparisons: games with the same number share the seed and the opening, so a
  difference in P1 win rate between two conditions (or two strengths) is estimated on
  pairs where both games are valid: exact McNemar test on the discordant pairs and
  Newcombe's (1998, method 10) score interval for a paired difference of proportions.
* Outcome distribution: chi-square test of independence on the conditions x {P1, P2, draw} table.
* Draws as half (sensitivity): paired t-test on the per-pair score difference (1 / 0.5 / 0).
* Draws excluded (sensitivity): difference in P1's share of decisive games; percentile CI and
  two-sided p from a paired bootstrap over game numbers (100,000 resamples, fixed seed). A pair
  is one of 9 kinds (A's result x B's result), so a resample of n pairs is a multinomial draw
  of the 9 counts: the same distribution as resampling pairs, in milliseconds.
* Power: mde_80 = smallest true difference a test detects with 80% power at two-sided
  alpha = 0.05 (unadjusted), for the actual n: McNemar via Connor (1987) with the observed
  share of discordant pairs; one-sample binomial / t formulas; chi-square via the noncentral
  chi-square (as Cramér's V).
* Live rules (RQ1): B5-PEN* / B7-PEN* = FREE game on seeds whose random first move is not the
  centre, PEN game on centre-first seeds (exactly what a full PEN run plays).
* Holm correction over every test in stats_tests.csv as one family.

Design v2 (see conditions.py): the main centre-penalty test is B5/B7-PEN-C vs FREE-C
(move 1 forced to the centre). B5/B7-PEN are used only on the seeds whose random first
move is the centre (secondary test); PEN rows on other seeds, kept from before the design
change, are left out (they are move-for-move copies of FREE, which is checked). The BAN2
control "B7-PEN*" is the FREE game on non-centre-first seeds and the PEN game on
centre-first seeds, which is exactly what a full B7-PEN run would contain.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.contingency_tables import mcnemar
from statsmodels.stats.multitest import multipletests

from .bots import BOT_LABEL
from .conditions import CONDITIONS, DISPLAY_ORDER, in_subset, strength_level
from .paths import RESULTS_DIR

VALID = ("P1_win", "P2_win", "draw")
Z = 1.959963984540054
LEVEL_TITLE = {
    "lower": "Lower strength (5×5 Medium, 6×6 Normal, 7×7 Hard)",
    "higher": "Higher strength (5×5 Hard, 6×6 Machine God, 7×7 Danger)",
}
FAM_MAIN = "Centre penalty, forced centre (main): PEN-C − FREE-C"
FAM_BLOCK = "Centre blocked: BLOCK − FREE"
FAM_BAN = "Two banned patterns: BAN2 − PEN"
FAM_SUBSET = "Centre penalty, centre-first subset (secondary): PEN − FREE"
FAM_CHI = "Outcome distribution (chi-square)"
FAM_STRENGTH = "Strength effect (higher − lower)"
FAM_K = "K sensitivity: K=2 − K=4"
FAM_50 = "P1 vs 50%, draws excluded"
FAM_50H = "P1 vs 50%, draws as half"
FAM_HALF = "Paired comparison, draws as half (score): A − B"
FAM_DEC = "Paired comparison, draws excluded (share of decisive games): A − B"
BOOT_B, BOOT_SEED = 100_000, 20261221
# (family, condition A, control B); "B7-PEN*" is the reconstructed PEN control (module docstring)
PAIRS = [(FAM_MAIN, "B5-PEN-C", "B5-FREE-C"), (FAM_MAIN, "B7-PEN-C", "B7-FREE-C"),
         (FAM_BLOCK, "B5-BLOCK", "B5-FREE"), (FAM_BLOCK, "B7-BLOCK", "B7-FREE"),
         (FAM_BAN, "B7-BAN2", "B7-PEN*")]
CHI_PAIRS = [("B5-FREE-C", "B5-PEN-C"), ("B7-FREE-C", "B7-PEN-C"), ("B5-FREE", "B5-BLOCK"),
             ("B7-FREE", "B7-BLOCK")]
K_CHECK = ["B5-FREE", "B6-BASE"]
SUMMARY_ORDER = [c for c in DISPLAY_ORDER]
for _b in (5, 7):
    SUMMARY_ORDER.insert(SUMMARY_ORDER.index(f"B{_b}-PEN") + 1, f"B{_b}-PEN*")


# ------------------------------------------------------------------ loading
def read_csv_safe(path: Path) -> pd.DataFrame:
    """Read a run CSV without modifying it: drop a torn last line (a run may still be
    writing) and keep the first complete row per game_id, as the runner's resume does."""
    text = path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        text = text[: text.rfind("\n") + 1]
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return pd.DataFrame()
    width = len(rows[0])
    rows = [r for r in rows if None not in r and len(r) == width]
    df = pd.DataFrame(rows).drop_duplicates(subset="game_id", keep="first")
    for col in ("game_id", "num_moves", "x_opening_redraws"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in ("duration_ms", "x_max_move_ms"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ("centre_played_first_move", "double_turn_triggered"):
        df[col] = df[col].astype(str).str.lower() == "true"
    return df


def load_run(run_dir: Path) -> pd.DataFrame:
    """All rows of a run (nothing filtered)."""
    frames = [read_csv_safe(p) for p in sorted(run_dir.glob("*.csv"))]
    frames = [f for f in frames if len(f)]
    if not frames:
        raise SystemExit(f"no CSVs in {run_dir}")
    df = pd.concat(frames, ignore_index=True)
    df["board_n"] = df["board"].str[0].astype(int)
    df["seed"] = df["seed"].astype("int64")
    df["level"] = [strength_level(b, s) for b, s in zip(df.board_n, df.strength)]
    df["valid"] = df["result"].isin(VALID)
    df["p1_win"] = (df["result"] == "P1_win").astype(int)
    df["score"] = df["result"].map({"P1_win": 1.0, "draw": 0.5, "P2_win": 0.0})
    return df


def run_subsets(run_dir: Path) -> dict:
    meta = run_dir / "run_meta.json"
    return json.loads(meta.read_text(encoding="utf-8")).get("subsets", {}) if meta.exists() else {}


def apply_design(df: pd.DataFrame, subsets: dict) -> tuple[pd.DataFrame, dict]:
    """Keep, for subset conditions, only the rows on the seeds the subset selects."""
    keep = pd.Series(True, index=df.index)
    excluded = {}
    for cid, subset in subsets.items():
        m = df.condition_id == cid
        ok = pd.Series([in_subset(subset, b, s) for b, s in zip(df.board_n[m], df.seed[m])], index=df.index[m],
                       dtype=bool)
        keep.loc[ok.index] = ok
        for st, g in df[m & ~keep].groupby("strength"):
            excluded[f"{cid}_{st}"] = int(len(g))
    return df[keep].copy(), excluded


def pen_free_identity(df_all: pd.DataFrame) -> list[dict]:
    """On seeds whose random first move is not the centre, a PEN game should be the FREE game."""
    out = []
    for b in (5, 7):
        for st in sorted(df_all[df_all.board_n == b].strength.unique()):
            f = df_all[(df_all.condition_id == f"B{b}-FREE") & (df_all.strength == st)].set_index("game_id")
            p = df_all[(df_all.condition_id == f"B{b}-PEN") & (df_all.strength == st)].set_index("game_id")
            ids = [i for i in f.index.intersection(p.index)
                   if not in_subset("centre_first", b, int(f.loc[i, "seed"]))]
            same = int((f.loc[ids, "move_sequence"] == p.loc[ids, "move_sequence"]).sum()) if ids else 0
            out.append({"board": f"{b}x{b}", "strength": st, "pairs": len(ids), "identical": same})
    return out


def reconstruct_pen(df: pd.DataFrame, board: int) -> pd.DataFrame:
    """B7-PEN* : the FREE game on non-centre-first seeds, the PEN game on centre-first seeds."""
    free = df[df.condition_id == f"B{board}-FREE"]
    pen = df[df.condition_id == f"B{board}-PEN"]
    cf = free[[in_subset("centre_first", board, s) for s in free.seed]]
    rows = pd.concat([free.drop(cf.index), pen], ignore_index=True)
    rows["condition_id"] = f"B{board}-PEN*"
    return rows


# ------------------------------------------------------------------ intervals
def wilson(k: int, n: int, z: float = Z) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def newcombe_paired(a: int, b: int, c: int, d: int, z: float = Z) -> tuple[float, float, float]:
    """Difference p_A - p_B for paired binary data, Newcombe (1998) method 10.
    a: both 1, b: A=1 B=0, c: A=0 B=1, d: both 0. Returns (diff, lo, hi)."""
    n = a + b + c + d
    if n == 0:
        return (math.nan, math.nan, math.nan)
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = wilson(a + b, n, z)
    l2, u2 = wilson(a + c, n, z)
    den = (a + b) * (c + d) * (a + c) * (b + d)
    # phi as in Fagerland, Lydersen & Laake (2014), "Newcombe hybrid score" interval
    num = max(a * d - b * c - n / 2, 0.0) if a * d > b * c else (a * d - b * c)
    phi = num / math.sqrt(den) if den > 0 else 0.0
    delta = math.sqrt(max((p1 - l1) ** 2 - 2 * phi * (p1 - l1) * (u2 - p2) + (u2 - p2) ** 2, 0.0))
    eps = math.sqrt(max((u1 - p1) ** 2 - 2 * phi * (u1 - p1) * (p2 - l2) + (p2 - l2) ** 2, 0.0))
    diff = p1 - p2
    return (diff, diff - delta, diff + eps)


# ------------------------------------------------------------------ power
ALPHA, POWER = 0.05, 0.80


def _z(alpha=ALPHA, power=POWER):
    return stats.norm.ppf(1 - alpha / 2), stats.norm.ppf(power)


def mde_paired(n: int, p_disc: float, alpha=ALPHA, power=POWER) -> float:
    """Smallest |p_A - p_B| a McNemar test detects (Connor 1987):
    n = (za sqrt(pd) + zb sqrt(pd - d^2))^2 / d^2, pd = share of discordant pairs."""
    if n <= 0 or not p_disc or p_disc <= 0:
        return math.nan
    za, zb = _z(alpha, power)
    f = lambda d: (za * math.sqrt(p_disc) + zb * math.sqrt(max(p_disc - d * d, 0.0))) ** 2 / (d * d) - n  # noqa: E731
    hi = math.sqrt(p_disc)
    if f(hi) > 0:
        return math.nan
    from scipy.optimize import brentq
    return brentq(f, 1e-9, hi)


def mde_one_sample(n: int, p0: float = 0.5, alpha=ALPHA, power=POWER) -> float:
    """Smallest |p - p0| a two-sided one-sample proportion test detects (normal approximation)."""
    if n <= 0:
        return math.nan
    za, zb = _z(alpha, power)
    f = lambda d: math.sqrt(n) * d - (za * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt((p0 + d) * (1 - p0 - d)))  # noqa: E731
    if f(1 - p0 - 1e-9) < 0:
        return math.nan
    from scipy.optimize import brentq
    return brentq(f, 1e-9, 1 - p0 - 1e-9)


def mde_mean(n: int, sd: float, alpha=ALPHA, power=POWER) -> float:
    """Smallest mean difference a two-sided one-sample / paired t-test detects (normal approx.)."""
    if n <= 1 or not sd == sd:
        return math.nan
    za, zb = _z(alpha, power)
    return (za + zb) * sd / math.sqrt(n)


def mde_chi2(n: int, dof: int, alpha=ALPHA, power=POWER) -> float:
    """Smallest Cohen's w (= Cramér's V for a 2-row table) a chi-square test detects."""
    if n <= 0 or dof <= 0:
        return math.nan
    from scipy.optimize import brentq
    crit = stats.chi2.ppf(1 - alpha, dof)
    lam = brentq(lambda L: stats.ncx2.sf(crit, dof, L) - power, 1e-6, 1e4)
    return math.sqrt(lam / n)


# ------------------------------------------------------------------ summary
def summarize(df: pd.DataFrame, subsets: dict | None = None) -> pd.DataFrame:
    subsets = subsets or {}
    rows = []
    for (cid, strength), g in df.groupby(["condition_id", "strength"], sort=False):
        v = g[g.valid]
        n = len(v)
        res = g["result"].value_counts()
        p1, p2, dr = int(res.get("P1_win", 0)), int(res.get("P2_win", 0)), int(res.get("draw", 0))
        dec = p1 + p2
        wt = v.loc[v.result != "draw", "win_type"].value_counts()
        board = int(g.board_n.iloc[0])
        s = v["score"].to_numpy(dtype=float)
        se = s.std(ddof=1) / math.sqrt(n) if n > 1 else math.nan
        tcrit = stats.t.ppf(0.975, n - 1) if n > 1 else math.nan
        row = {
            "condition_id": cid,
            "seeds": ("centre-first only" if subsets.get(cid) == "centre_first"
                      else "reconstructed (live rules)" if cid.endswith("*") else "all"),
            "board": f"{board}x{board}", "strength": strength,
            "level": g.level.iloc[0], "bot": BOT_LABEL.get(g.x_bot_key.iloc[0], g.x_bot_key.iloc[0]),
            "engine_used": g.engine_used.iloc[0],
            "games_total": len(g), "games_valid": n,
            "aborted": int(res.get("aborted", 0)), "bot_timeout": int(res.get("bot_timeout", 0)),
            "error": int(res.get("error", 0)),
            "p1_wins": p1, "p2_wins": p2, "draws": dr,
        }
        for name, k in (("p1", p1), ("p2", p2), ("draw", dr)):
            lo, hi = wilson(k, n)
            row[f"{name}_rate"], row[f"{name}_ci_lo"], row[f"{name}_ci_hi"] = (k / n if n else math.nan), lo, hi
        lo, hi = wilson(p1, dec)
        row.update({
            "p1_share_decisive": p1 / dec if dec else math.nan, "p1_share_ci_lo": lo, "p1_share_ci_hi": hi,
            "binom_p_draws_excluded": stats.binomtest(p1, dec, 0.5).pvalue if dec else math.nan,
            "p1_score": s.mean() if n else math.nan, "p1_score_sd": s.std(ddof=1) if n > 1 else math.nan,
            "p1_score_ci_lo": s.mean() - tcrit * se if n > 1 else math.nan,
            "p1_score_ci_hi": s.mean() + tcrit * se if n > 1 else math.nan,
            "ttest_p_draws_half": (stats.ttest_1samp(s, 0.5).pvalue if n > 1 and s.std() > 0 else math.nan),
            "net_advantage_pp": 100.0 * (p1 - p2) / n if n else math.nan,
            "wins_pattern": int(wt.get("pattern", 0)), "wins_line": int(wt.get("line", 0)),
            "wins_chain": int(wt.get("chain", 0)),
            "mean_moves": v.num_moves.astype(float).mean(), "median_moves": v.num_moves.astype(float).median(),
            "sd_moves": v.num_moves.astype(float).std(ddof=1),
            "centre_first_games": int(g.centre_played_first_move.sum()),
            "double_turn_games": int(g.double_turn_triggered.sum()),
            "opening_redraws": int(g.x_opening_redraws.sum()),
            "unique_games_pct": 100.0 * g.move_sequence.nunique() / len(g),
            "mean_game_s": g.duration_ms.mean() / 1000.0,
        })
        rows.append(row)
    order = {c: i for i, c in enumerate(SUMMARY_ORDER)}
    out = pd.DataFrame(rows)
    out["_l"] = out.level.map({"lower": 0, "higher": 1})
    out["_c"] = out.condition_id.map(order).fillna(len(order))
    return out.sort_values(["_l", "_c"]).drop(columns=["_l", "_c"]).reset_index(drop=True)


# ------------------------------------------------------------------ tests
def _paired(x: pd.DataFrame, y: pd.DataFrame) -> dict:
    """Paired P1-win comparison of x vs y on game_ids where both games are valid."""
    xv = x[x.valid].set_index("game_id")["p1_win"]
    yv = y[y.valid].set_index("game_id")["p1_win"]
    common = xv.index.intersection(yv.index)
    xa, ya = xv.loc[common].to_numpy(), yv.loc[common].to_numpy()
    a = int(((xa == 1) & (ya == 1)).sum())
    b = int(((xa == 1) & (ya == 0)).sum())
    c = int(((xa == 0) & (ya == 1)).sum())
    d = int(((xa == 0) & (ya == 0)).sum())
    diff, lo, hi = newcombe_paired(a, b, c, d)
    if len(common) == 0:
        p = math.nan  # nothing to compare (left out of the Holm family)
    else:
        p = mcnemar([[a, b], [c, d]], exact=True).pvalue if (b + c) > 0 else 1.0
    return {"n": len(common), "discordant": b + c, "a_only": b, "b_only": c,
            "effect": 100 * diff, "effect_ci_lo": 100 * lo, "effect_ci_hi": 100 * hi, "p_raw": float(p)}


def _paired_score(x: pd.DataFrame, y: pd.DataFrame) -> dict:
    """Paired difference in P1 score (win 1, draw 0.5, loss 0), x − y, on pairs with both games valid."""
    xs = x[x.valid].set_index("game_id")["score"]
    ys = y[y.valid].set_index("game_id")["score"]
    common = xs.index.intersection(ys.index)
    d = (xs.loc[common] - ys.loc[common]).to_numpy(dtype=float)
    n = len(d)
    if n < 2:
        return {"n": n, "effect": math.nan, "lo": math.nan, "hi": math.nan, "p": math.nan, "sd": math.nan}
    m, sd = d.mean(), d.std(ddof=1)
    if sd == 0:
        return {"n": n, "effect": 100 * m, "lo": 100 * m, "hi": 100 * m, "p": 1.0 if m == 0 else 0.0, "sd": 0.0}
    h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
    return {"n": n, "effect": 100 * m, "lo": 100 * (m - h), "hi": 100 * (m + h),
            "p": float(stats.ttest_1samp(d, 0.0).pvalue), "sd": sd}


def _paired_decisive(x: pd.DataFrame, y: pd.DataFrame, b: int = BOOT_B, seed: int = BOOT_SEED) -> dict:
    """x − y in P1's share of decisive games, paired bootstrap over game numbers with both games valid."""
    xv, yv = x[x.valid].set_index("game_id")["result"], y[y.valid].set_index("game_id")["result"]
    common = xv.index.intersection(yv.index)
    xr, yr = xv.loc[common].to_numpy(), yv.loc[common].to_numpy()
    code = {"P1_win": 0, "P2_win": 1, "draw": 2}
    kind = np.array([3 * code[a] + code[b_] for a, b_ in zip(xr, yr)], dtype=np.int64)
    n = len(kind)
    nan = {"n": n, "effect": math.nan, "lo": math.nan, "hi": math.nan, "p": math.nan, "se": math.nan}
    counts = np.bincount(kind, minlength=9)
    xa, xb = np.arange(9) // 3, np.arange(9) % 3  # A's and B's result of each kind
    xw, xd, yw, yd = (xa == 0), (xa != 2), (xb == 0), (xb != 2)
    if n < 2 or counts[xd].sum() == 0 or counts[yd].sum() == 0:
        return nan
    est = counts[xw].sum() / counts[xd].sum() - counts[yw].sum() / counts[yd].sum()
    m = np.random.default_rng(seed).multinomial(n, counts / n, size=b)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = m[:, xw].sum(1) / m[:, xd].sum(1) - m[:, yw].sum(1) / m[:, yd].sum(1)
    d = d[np.isfinite(d)]
    lo, hi = np.percentile(d, [2.5, 97.5])
    p = min(1.0, 2 * min((1 + (d <= 0).sum()) / (len(d) + 1), (1 + (d >= 0).sum()) / (len(d) + 1)))
    return {"n": n, "effect": 100 * est, "lo": 100 * lo, "hi": 100 * hi, "p": float(p), "se": float(d.std(ddof=1))}


def run_tests(df: pd.DataFrame, summ: pd.DataFrame, ksens: pd.DataFrame | None = None) -> pd.DataFrame:
    tests: list[dict] = []
    base = {"family": "", "board": "", "level": "", "strength": "", "condition_a": "", "condition_b": "",
            "n": 0, "statistic": math.nan, "df": math.nan, "effect": math.nan, "effect_unit": "",
            "effect_ci_lo": math.nan, "effect_ci_hi": math.nan, "p_raw": math.nan, "mde_80": math.nan,
            "mde_unit": "", "method": "", "note": ""}

    def add(**kw):
        t = dict(base)
        t.update(kw)
        tests.append(t)

    def add_paired(family, x, y, a_name, b_name, level, strength, unit="pp (A − B)", method=None, note=""):
        r = _paired(x, y)
        add(family=family, board=x.board.iloc[0], level=level, strength=strength, condition_a=a_name,
            condition_b=b_name, n=r["n"], statistic=r["discordant"], effect=r["effect"], effect_unit=unit,
            effect_ci_lo=r["effect_ci_lo"], effect_ci_hi=r["effect_ci_hi"], p_raw=r["p_raw"],
            mde_80=100 * mde_paired(r["n"], r["discordant"] / r["n"] if r["n"] else math.nan), mde_unit="pp",
            method=method or "paired by game number (same seed); exact McNemar test; Newcombe paired score CI",
            note=(note + "; " if note else "")
            + f"discordant pairs: {r['a_only']} only A's P1 won, {r['b_only']} only B's P1 won")

    # 1-2. each condition vs 50% (the centre-first PEN subsets are only used in the secondary test;
    # B5/B7-PEN* are the live rules for RQ1)
    for r in summ[summ.seeds != "centre-first only"].itertuples():
        dec = r.p1_wins + r.p2_wins
        add(family=FAM_50, board=r.board, level=r.level, strength=r.strength,
            condition_a=r.condition_id, n=dec, statistic=r.p1_wins,
            effect=100 * (r.p1_share_decisive - 0.5), effect_unit="pp above 50% (share of decisive games)",
            effect_ci_lo=100 * (r.p1_share_ci_lo - 0.5), effect_ci_hi=100 * (r.p1_share_ci_hi - 0.5),
            p_raw=r.binom_p_draws_excluded, mde_80=100 * mde_one_sample(dec), mde_unit="pp",
            method="exact binomial test, two-sided; Wilson CI")
        add(family=FAM_50H, board=r.board, level=r.level, strength=r.strength,
            condition_a=r.condition_id, n=r.games_valid,
            effect=100 * (r.p1_score - 0.5), effect_unit="pp above 50% (mean score)",
            effect_ci_lo=100 * (r.p1_score_ci_lo - 0.5), effect_ci_hi=100 * (r.p1_score_ci_hi - 0.5),
            p_raw=r.ttest_p_draws_half, mde_80=100 * mde_mean(r.games_valid, r.p1_score_sd), mde_unit="pp",
            method="one-sample t-test on scores 1/0.5/0; t interval")

    for level in ("lower", "higher"):
        lv = df[df.level == level]
        # 3. paired differences in P1 win rate (main penalty test first)
        for fam, a_, b_ in PAIRS:
            x = lv[lv.condition_id == a_]
            y = reconstruct_pen(lv, int(b_[1])) if b_.endswith("*") else lv[lv.condition_id == b_]
            if not len(x) or not len(y):
                continue
            add_paired(fam, x, y, a_, b_, level, x.strength.iloc[0],
                       note=("B7-PEN* = FREE game on non-centre-first seeds, PEN game on centre-first seeds"
                             if b_.endswith("*") else ""))
            q = _paired_score(x, y)
            add(family=FAM_HALF, board=x.board.iloc[0], level=level, strength=x.strength.iloc[0],
                condition_a=a_, condition_b=b_, n=q["n"], effect=q["effect"], effect_unit="pp (mean score, A − B)",
                effect_ci_lo=q["lo"], effect_ci_hi=q["hi"], p_raw=q["p"],
                mde_80=100 * mde_mean(q["n"], q["sd"]), mde_unit="pp",
                method="paired by game number; paired t-test on score differences (draws = 0.5); t interval",
                note=f"sensitivity analysis for: {fam}")
            q = _paired_decisive(x, y)
            add(family=FAM_DEC, board=x.board.iloc[0], level=level, strength=x.strength.iloc[0],
                condition_a=a_, condition_b=b_, n=q["n"], effect=q["effect"],
                effect_unit="pp (P1 share of decisive games, A − B)", effect_ci_lo=q["lo"], effect_ci_hi=q["hi"],
                p_raw=q["p"], mde_80=100 * (sum(_z()) * q["se"]) if q["se"] == q["se"] else math.nan,
                mde_unit="pp",
                method=f"paired bootstrap over game numbers ({BOOT_B:,} resamples, seed {BOOT_SEED}); "
                       "percentile CI; two-sided bootstrap p",
                note=f"sensitivity analysis for: {fam}")
        # 4. secondary: PEN vs FREE on the seeds whose random first move was the centre
        for b in (5, 7):
            f_, p_ = lv[lv.condition_id == f"B{b}-FREE"], lv[lv.condition_id == f"B{b}-PEN"]
            if not len(f_) or not len(p_):
                continue
            ids = set(f_.loc[f_.centre_played_first_move, "game_id"])
            add_paired(FAM_SUBSET, p_[p_.game_id.isin(ids)], f_[f_.game_id.isin(ids)], f"B{b}-PEN",
                       f"B{b}-FREE", level, f_.strength.iloc[0],
                       method="seeds whose random first move was the centre; paired; exact McNemar; Newcombe CI")
        # 5. outcome distributions (chi-square)
        for a_, b_ in CHI_PAIRS:
            sub = lv[lv.condition_id.isin([a_, b_]) & lv.valid]
            if sub.condition_id.nunique() < 2:
                continue
            tab = pd.crosstab(sub.condition_id, sub.result).reindex(index=[a_, b_], columns=list(VALID),
                                                                     fill_value=0)
            tab = tab.loc[:, tab.sum(axis=0) > 0]
            if tab.shape[1] < 2:
                continue
            chi2, p, dof, exp = stats.chi2_contingency(tab.to_numpy(), correction=False)
            nn = int(tab.to_numpy().sum())
            v = math.sqrt(chi2 / (nn * (min(tab.shape) - 1))) if nn else math.nan
            add(family=FAM_CHI, board=sub.board.iloc[0], level=level, strength=sub.strength.iloc[0],
                condition_a=a_, condition_b=b_, n=nn, statistic=chi2, df=dof, effect=v,
                effect_unit="Cramér's V", p_raw=p, mde_80=mde_chi2(nn, dof), mde_unit="Cramér's V",
                method="chi-square test of independence, 2 conditions × {P1, P2, draw}",
                note=("min expected count < 5; " if (exp < 5).any() else "")
                + "treats the paired samples as independent (conservative)")

    # 6. strength effect per condition: higher − lower
    subset_ids = set(summ.loc[summ.seeds == "centre-first only", "condition_id"])
    for cid in DISPLAY_ORDER:
        if cid in subset_ids:
            continue
        lo_, hi_ = df[(df.condition_id == cid) & (df.level == "lower")], df[(df.condition_id == cid) & (df.level == "higher")]
        if not len(lo_) or not len(hi_):
            continue
        add_paired(FAM_STRENGTH, hi_, lo_, cid, cid, "both", f"{hi_.strength.iloc[0]} vs {lo_.strength.iloc[0]}",
                   unit="pp (higher − lower)",
                   method="paired by game number (same seed and opening); exact McNemar; Newcombe CI")

    # 7. K sensitivity: the K=2 check run against the main run's K=4 games with the same numbers
    if ksens is not None and len(ksens):
        for cid in K_CHECK:
            k2 = ksens[(ksens.condition_id == cid) & (ksens.level == "lower")]
            if not len(k2):
                continue
            k4 = df[(df.condition_id == cid) & (df.strength == k2.strength.iloc[0]) & df.game_id.isin(k2.game_id)]
            if not len(k4):
                continue
            add_paired(FAM_K, k2, k4, f"{cid} K=2", f"{cid} K=4", "lower", k2.strength.iloc[0],
                       unit="pp (K=2 − K=4)",
                       method="same game numbers (seeds); exact McNemar; Newcombe CI")
            sub = pd.concat([k2.assign(_k="K=2"), k4.assign(_k="K=4")])
            sub = sub[sub.valid]
            tab = pd.crosstab(sub._k, sub.result).reindex(columns=list(VALID), fill_value=0)
            tab = tab.loc[:, tab.sum(axis=0) > 0]
            if tab.shape[0] == 2 and tab.shape[1] >= 2:
                chi2, p, dof, _e = stats.chi2_contingency(tab.to_numpy(), correction=False)
                nn = int(tab.to_numpy().sum())
                add(family=FAM_K, board=k2.board.iloc[0], level="lower", strength=k2.strength.iloc[0],
                    condition_a=f"{cid} K=2", condition_b=f"{cid} K=4", n=nn, statistic=chi2, df=dof,
                    effect=math.sqrt(chi2 / nn) if nn else math.nan, effect_unit="Cramér's V", p_raw=p,
                    mde_80=mde_chi2(nn, dof), mde_unit="Cramér's V", method="chi-square, K × {P1, P2, draw}")

    out = pd.DataFrame(tests)
    ok = out.p_raw.notna()
    out["p_holm"] = math.nan
    if ok.any():
        out.loc[ok, "p_holm"] = multipletests(out.loc[ok, "p_raw"], method="holm")[1]
    out["significant_holm_0.05"] = out.p_holm < 0.05
    out.insert(0, "test_id", [f"T{i + 1:02d}" for i in range(len(out))])
    return out


# ------------------------------------------------------------------ figures
def _style():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
        "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#d9d9d9", "grid.linewidth": 0.5,
        "axes.axisbelow": True, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
        "savefig.dpi": 300, "savefig.bbox": "tight", "hatch.linewidth": 0.6, "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })
    return plt


STAMP = {"text": ""}  # set by analyze() while the run is unfinished


def _save(fig, path: Path) -> None:
    """300 dpi PNG and a vector PDF next to it."""
    if STAMP["text"]:
        fig.text(0.995, 1.0, STAMP["text"], ha="right", va="bottom", fontsize=7, fontweight="bold",
                 bbox={"facecolor": "white", "edgecolor": "black", "linewidth": 0.6, "pad": 2})
    fig.savefig(path)
    fig.savefig(Path(path).with_suffix(".pdf"))


def _x_positions(conds):
    """x positions with a gap between boards."""
    xs, x, prev = [], 0.0, None
    for c in conds:
        b = CONDITIONS[c].board
        if prev is not None and b != prev:
            x += 0.6
        xs.append(x)
        x += 1.0
        prev = b
    return np.array(xs)


def _cond_ticks(ax, xs, conds):
    rot = len(conds) > 8
    ax.set_xticks(xs, conds, rotation=30 if rot else 0, ha="right" if rot else "center")


def fig_p1_rate(summ: pd.DataFrame, path: Path) -> None:
    plt = _style()
    levels = [lv for lv in ("lower", "higher") if (summ.level == lv).any()]
    fig, axes = plt.subplots(len(levels), 1, figsize=(7.0, 2.8 * len(levels)), squeeze=False)
    for ax, lv in zip(axes[:, 0], levels):
        s = summ[(summ.level == lv) & (summ.seeds == "all")]
        conds = list(s.condition_id)
        xs = _x_positions(conds)
        r = 100 * s.p1_share_decisive.to_numpy()
        err = np.vstack([r - 100 * s.p1_share_ci_lo.to_numpy(), 100 * s.p1_share_ci_hi.to_numpy() - r])
        for x, y, c in zip(xs, r, conds):
            forced = CONDITIONS[c].forced_centre
            ax.bar(x, y, width=0.7, color="#ffffff" if forced else "#bdbdbd", edgecolor="black",
                   linewidth=0.5 if forced else 0, hatch="////" if forced else "", hatchcolor="#525252")
        ax.errorbar(xs, r, yerr=err, fmt="none", ecolor="black", elinewidth=0.8, capsize=2.5, capthick=0.8)
        ax.axhline(50, color="black", linestyle=(0, (4, 3)), linewidth=0.8)
        _cond_ticks(ax, xs, conds)
        ax.set_ylim(0, 100)
        ax.set_title(LEVEL_TITLE[lv])
        ax.set_ylabel("P1 share of decisive\ngames, % (95% Wilson CI)")
    fig.tight_layout(h_pad=1.2)
    fig.text(0.5, -0.01, "P1 wins / (P1 wins + P2 wins); draws excluded. Dashed line: 50% (no first-player "
             "advantage). Hatched bars: move 1 forced to the centre (-C conditions).", ha="center", va="top",
             fontsize=7)
    _save(fig, path)
    plt.close(fig)


WIN_TYPES = [  # (column, label, fill, hatch) - readable in black and white
    ("wins_pattern", "Pattern win", "#525252", ""),
    ("wins_line", "Line win", "#969696", "////"),
    ("wins_chain", "Chain win (full board)", "#d9d9d9", ""),
    ("draws", "Draw", "#ffffff", ".."),
]


def fig_win_types(summ: pd.DataFrame, path: Path) -> None:
    plt = _style()
    levels = [lv for lv in ("lower", "higher") if (summ.level == lv).any()]
    fig, axes = plt.subplots(len(levels), 1, figsize=(7.0, 2.8 * len(levels)), squeeze=False)
    for ax, lv in zip(axes[:, 0], levels):
        s = summ[(summ.level == lv) & (summ.seeds == "all")]
        conds = list(s.condition_id)
        xs = _x_positions(conds)
        bottom = np.zeros(len(s))
        for col, label, fill, hatch in WIN_TYPES:
            share = 100 * s[col].to_numpy() / s.games_valid.to_numpy()
            ax.bar(xs, share, width=0.7, bottom=bottom, color=fill, hatch=hatch, edgecolor="white",
                   linewidth=0.8, hatchcolor="black", label=label)
            bottom += share
        # outline the whole bar so the white "draw" segment stays visible on paper
        ax.bar(xs, bottom, width=0.7, fill=False, edgecolor="black", linewidth=0.5)
        _cond_ticks(ax, xs, conds)
        ax.set_ylim(0, 100)
        ax.set_title(LEVEL_TITLE[lv])
    for ax in axes[:, 0]:
        ax.set_ylabel("Share of valid games, %")
    fig.tight_layout(h_pad=1.2)
    from matplotlib.patches import Patch

    handles = [Patch(facecolor=fill, hatch=hatch, edgecolor="black", linewidth=0.5, label=label)
               for _col, label, fill, hatch in WIN_TYPES]
    fig.legend(handles=handles, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 0.0), frameon=False)
    _save(fig, path)
    plt.close(fig)


def fig_strength(summ: pd.DataFrame, path: Path) -> None:
    plt = _style()
    main = summ[summ.seeds == "all"]
    conds = [c for c in DISPLAY_ORDER if ((main.condition_id == c) & (main.level == "lower")).any()
             and ((main.condition_id == c) & (main.level == "higher")).any()]
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    if not conds:
        ax.text(0.5, 0.5, "needs both strength levels", ha="center", va="center", transform=ax.transAxes)
        _save(fig, path)
        plt.close(fig)
        return
    xs = _x_positions(conds)
    for off, lv, fill, hatch in ((-0.19, "lower", "#d9d9d9", ""), (0.19, "higher", "#636363", "")):
        s = main[main.level == lv].set_index("condition_id").loc[conds]
        r = 100 * s.p1_rate.to_numpy()
        err = np.vstack([r - 100 * s.p1_ci_lo.to_numpy(), 100 * s.p1_ci_hi.to_numpy() - r])
        ax.bar(xs + off, r, width=0.36, color=fill, hatch=hatch, edgecolor="black", linewidth=0.4,
               label={"lower": "Lower strength (Medium / Normal / Hard)",
                      "higher": "Higher strength (Hard / Machine God / Danger)"}[lv])
        ax.errorbar(xs + off, r, yerr=err, fmt="none", ecolor="black", elinewidth=0.8, capsize=2, capthick=0.8)
    _cond_ticks(ax, xs, conds)
    ax.set_ylim(0, 100)
    ax.set_ylabel("P1 win rate, % (95% Wilson CI)\ndraws count as non-wins")
    ax.set_title("P1 win rate at lower vs higher strength")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.24), frameon=False, ncol=2)
    _save(fig, path)
    plt.close(fig)


# ------------------------------------------------------------------ main
def plan_progress(run_dir: Path, df_all: pd.DataFrame) -> dict:
    """Planned games of the run (its run_meta.json) and how many of them are in the CSVs."""
    meta_path = run_dir / "run_meta.json"
    if not meta_path.exists():
        return {"games_planned": None, "games_done": None, "complete": None}
    from .runner import build_tasks

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not all(k in meta for k in ("conditions", "levels", "games", "k", "master_seed")):
        return {"games_planned": None, "games_done": None, "complete": None}
    tasks = build_tasks(run_dir, meta["conditions"], meta["levels"], meta["games"], meta["k"],
                        meta["master_seed"], 1.0, subsets=meta.get("subsets", {}))
    have = set(zip(df_all.condition_id, df_all.strength, df_all.game_id.astype(int)))
    done = sum((t.condition_id, t.strength, t.game_id) in have for t in tasks)
    return {"games_planned": len(tasks), "games_done": done, "complete": done == len(tasks)}


def energy_table(carbon_dir: Path, projects: list[str]) -> pd.DataFrame:
    """CodeCarbon sessions of the given projects, plus a total row."""
    from . import footprint

    frames = [footprint.read_emissions(carbon_dir, p) for p in projects]
    frames = [f for f in frames if len(f)]
    cols = ["project_name", "timestamp", "duration", "energy_consumed", "cpu_energy", "gpu_energy", "ram_energy",
            "emissions", "cpu_power", "gpu_power", "ram_power", "cpu_model", "gpu_model", "country_iso_code",
            "tracking_mode", "codecarbon_version"]
    if not frames:
        return pd.DataFrame(columns=cols)
    e = pd.concat(frames, ignore_index=True)[cols]
    total = {c: "" for c in cols}
    total.update(project_name="TOTAL", duration=e.duration.sum(), energy_consumed=e.energy_consumed.sum(),
                 cpu_energy=e.cpu_energy.sum(), gpu_energy=e.gpu_energy.sum(), ram_energy=e.ram_energy.sum(),
                 emissions=e.emissions.sum())
    return pd.concat([e, pd.DataFrame([total])], ignore_index=True)


def analyze(run_dir: Path, out_root: Path, ksens_dir: Path | None = None,
            carbon_dir: Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    df_all = load_run(run_dir)
    subsets = run_subsets(run_dir)
    df, excluded = apply_design(df_all, subsets)
    ksens = load_run(ksens_dir) if ksens_dir is not None else None
    live = [reconstruct_pen(df, b) for b in (5, 7)
            if (df.condition_id == f"B{b}-FREE").any() and (df.condition_id == f"B{b}-PEN").any()]
    summ = summarize(pd.concat([df] + live, ignore_index=True), subsets)
    tests = run_tests(df, summ, ksens)
    progress = plan_progress(run_dir, df_all)
    STAMP["text"] = (f"INTERIM: {progress['games_done']:,} of {progress['games_planned']:,} planned games"
                     if progress["complete"] is False else "")
    energy = energy_table(carbon_dir or RESULTS_DIR / "carbon",
                          [run_dir.name] + ([ksens_dir.name] if ksens_dir is not None else []))
    (out_root / "summary").mkdir(parents=True, exist_ok=True)
    (out_root / "figures").mkdir(parents=True, exist_ok=True)
    summ.to_csv(out_root / "summary" / "summary_table.csv", index=False, float_format="%.6g")
    tests.to_csv(out_root / "summary" / "stats_tests.csv", index=False, float_format="%.6g")
    energy.to_csv(out_root / "summary" / "energy.csv", index=False, float_format="%.6g")
    fig_p1_rate(summ, out_root / "figures" / "fig1_p1_win_rate.png")
    fig_win_types(summ, out_root / "figures" / "fig2_win_types.png")
    fig_strength(summ, out_root / "figures" / "fig3_strength.png")
    (out_root / "summary" / "source.json").write_text(json.dumps({
        "run_dir": run_dir.as_posix(), "ksens_dir": ksens_dir.as_posix() if ksens_dir else None,
        **progress, "games_read": int(len(df_all)), "games_used": int(len(df)), "games_valid": int(df.valid.sum()),
        "excluded_by_design": excluded,
        "excluded_by_design_note": "PEN rows on seeds whose random first move is not the centre, kept from "
                                   "before the design change; identical to FREE (see pen_equals_free_check)",
        "pen_equals_free_check": pen_free_identity(df_all),
        "ksens_games": int(len(ksens)) if ksens is not None else 0}, indent=2), encoding="utf-8")
    return summ, tests


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--ksens", default=None, help="K=2 sensitivity run folder")
    ap.add_argument("--carbon-dir", default=None, help="folder of emissions.csv (default results/carbon)")
    ap.add_argument("--out-root", default=str(RESULTS_DIR))
    args = ap.parse_args(argv)
    summ, tests = analyze(Path(args.run_dir).resolve(), Path(args.out_root).resolve(),
                          Path(args.ksens).resolve() if args.ksens else None,
                          Path(args.carbon_dir).resolve() if args.carbon_dir else None)
    print(f"{len(summ)} condition/strength rows, {len(tests)} tests, "
          f"{int(tests['significant_holm_0.05'].sum())} significant after Holm")


if __name__ == "__main__":
    main()
