# SPDX-License-Identifier: Apache-2.0
"""Detectors on declared metric pairs (Ontology `pair` rules): Broken relationship (5) and
Lead/lag (6), docs/04 §3. Both need a pair record; without one they write "needs pair".

Broken relationship: weekly values of the two metrics. The break is the last changepoint of
their ratio in the last 16 weeks. Chow's predictive-failure F-test: whether the weeks after the
break fit the relationship of the 20 weeks before it, Bonferroni over the candidate break weeks;
Spearman r before and after describes the pair, and r before must exceed 0.6 (a relationship that
didn't hold can't break). Money: the excess per month at the old ratio,
(ratio after − ratio before) × the second metric per month after the break. The ratio before
and after (version 2, #168, 0.41): the first metric's total over the second's (the 12 weeks
before the break, the weeks since), so one thin week can't carry the change; version 1 took the
mean of the weekly ratios and is kept, so a run made by it replays as made.
Version 3 (0.43.1, the 100-night test): when no break is found in the last 16 weeks, there is no
date (the weeks compared are still the last 8, but the words say the two have been drifting apart
over recent weeks; before, "decoupled on" named a date that slid a week every week), an open
item keeps the date it opened with (`findings._break_since`), and "tracked together for N weeks"
is measured: the longest stretch ending at the break over which the two moved together (rank
r ≥ 0.6), not the 20 weeks the test reads. The test, its p-value and the money are unchanged.
Version 4 (0.43.3): the stored parameters name the test as it is, Chow's predictive-failure
F-test (before, "χ² of residuals", kept for older runs). Nothing else changes.
Version 5 (0.43.5, the 100-night run of 2 Dec): "tracked together for N weeks" is the weeks the
check tested (the 20 before the break, whose rank r had to pass 0.6). Version 3's longest stretch
read 127–128 weeks on the sample, nearly all its history, beside a chart of about a quarter; a run
made by 3 or 4 keeps it, so it replays as made.
Version 6 (0.44, #240): an item still open says the date it opened with ("since",
`findings._break_since`), and its chart splits there, but the correlations and the ratio before
and since were measured at tonight's break (the 100-night run: "decoupled on 7 Sep" over
"r 0.78 → −0.03" and levels split at 14 Sep). Now the described slots (r before and after, the
ratio before and since and its change, the weeks before and after, the excess per month and the
money from it) are measured at the date the item reports: the date it opened with, carried into
the night's context (`Context.opened`), else tonight's break. The test, its p-value, the r gate and
the window stay at tonight's break. A run made by 5 or before replays as made.
Version 7 (#305): a week the second number is 0 has no ratio, so it is left out of the pair, as a
week with no rows is (before, one in the last 16 weeks gave the break search a NaN and stopped the
night). Under 8 of the last 16 weeks left (`2 × MIN_SEGMENT`), the pair is not tested.

Lead/lag: lagged Spearman over lags 1–8 weeks on 26+ weeks; the best lag's r against a seeded
permutation null of the best r over all lags (so choosing the lag is paid for). No money: an
insight for the Ontology, never a finding by itself.
Version 2 (owner, 10 Dec 2026): the test reads week-to-week changes (the last 2 × 26 + 8 changes,
from one more week of levels), as the pair suggestion does (`ontology.suggest`). On levels, two
unrelated numbers that drift (random walks) beat the 999 shuffles about 3 nights in 10; on their
changes about 1 in 100 or fewer. And its tests leave the night's Benjamini–Hochberg pool: a lead
never reaches the brief (Sweep's quiet "Also found" only), and its smallest p, 0.001, rarely
survives q 0.01 over the night's ~300 tests. They test in their own pool (`detect`, pool
`lead_lag`): Benjamini–Hochberg over the night's lead tests alone at the spec's q, and a lead
must beat every one of the 999 shuffles (p ≤ 0.001, `LEADS_P`). Version 1 (levels, the inside
pool) replays as made.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import numpy as np
from scipy import stats

from othor.engine.detectors import changepoint
from othor.engine.detectors.base import (
    PAISA,
    Context,
    Coverage,
    Result,
    SeriesIndex,
    Spec,
    dec,
    pval,
    register,
)

BROKEN = "broken_relationship"
LEADLAG = "lead_lag"
# broken relationship 2 (#168, 0.41): the ratio before and after is total over total; 1, the
# mean of weekly ratios, is kept so a run made by it replays as made (`Context.versions`)
# 3 (0.43.1): no date without a break, kept while open, weeks measured; 4 (0.43.3): the params
# name the test the code runs (Chow's predictive-failure F-test), not "χ² of residuals"
# 5 (0.43.5): the weeks together are the weeks the check tested, not the longest stretch
# 6 (0.44, #240): the described slots are measured at the date the item reports
# 7 (#305): a week the second number is 0 has no ratio and is left out
BROKEN_VERSION = "7"
# lead/lag 2 (owner, 10 Dec 2026): week-to-week changes, and its own pool; 1 (levels) is kept
LEADLAG_VERSION = "2"
VERSION = "1"  # what the two shared before #168
RECENT = 16
STRONG_DROP = 0.4
TOGETHER = 0.6  # the rank r a relationship needs before the break (the test's own bar)
PERMUTATIONS = 999
# lead/lag 2: the raw p a lead needs in its own pool, beating every one of the 999 shuffles. With
# changes that are jumpy week to week (white noise, differenced), the shuffles are a little
# generous: p < 0.01 fired about 5 in 100 unrelated pairs, p ≤ 0.001 about 1 in 100
LEADS_P = Decimal("0.001")
LEADS_POOL = "lead_lag"


def _aligned(
    ctx: Context, a: str, b: str, grain: str = "week"
) -> tuple[list[dt.date], np.ndarray, np.ndarray]:
    return aligned(ctx.series, a, b, grain)


def aligned(
    series: SeriesIndex, a: str, b: str, grain: str = "week"
) -> tuple[list[dt.date], np.ndarray, np.ndarray]:
    """The periods both metrics have a value for, and their values (the lead/lag chart reads
    the pair the same way, 0.41)."""
    sa, sb = series.get(a, grain), series.get(b, grain)
    if sa is None or sb is None:
        return [], np.array([]), np.array([])
    va = {p: v for p, v in zip(sa.periods, sa.values, strict=True) if np.isfinite(v)}
    vb = {p: v for p, v in zip(sb.periods, sb.values, strict=True) if np.isfinite(v)}
    ps = sorted(set(va) & set(vb))
    return ps, np.array([va[p] for p in ps]), np.array([vb[p] for p in ps])


def lead_r(x: np.ndarray, y: np.ndarray, lag: int) -> float:
    """How closely `y` follows `x` `lag` periods later: Spearman's r (lead/lag's own measure,
    which its chart's lead bars draw, 0.41)."""
    return float(stats.spearmanr(x[:-lag], y[lag:]).statistic)


def _pairs(ctx: Context, relation: str) -> list[dict[str, Any]]:
    return [p for p in ctx.spec.get("pairs", []) if p.get("relation") == relation]


def _result(ctx: Context, name: str, pair: dict[str, Any]) -> Result:
    a, b = pair["a"], pair["b"]
    return Result(
        detector=name,
        version=ctx.version(name, BROKEN_VERSION if name == BROKEN else LEADLAG_VERSION),
        series=[f"{a}|week||", f"{b}|week||"],
        metric=a,
        breakdown="",
        breakdown_value=None,
        window=(ctx.run_date, ctx.run_date),
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="down" if name == BROKEN else "none",
        money=None,
        money_basis="",
        entities=[a, b],
        family=f"pair:{pair['key']}",
    )


def broken(ctx: Context) -> tuple[list[Result], Coverage]:
    pairs = _pairs(ctx, "together")
    if not pairs:
        return [], Coverage(BROKEN, "could_not_run", 0, 0, "pairs", needs="pair")
    min_w = int(ctx.config(BROKEN).get("min_weeks", 20))
    out = []
    for pair in pairs:
        r = _result(ctx, BROKEN, pair)
        ps, x, y = _aligned(ctx, pair["a"], pair["b"])
        if r.version.isdigit() and int(r.version) >= 7:  # 7 (#305): no ratio where y is 0
            used = y != 0
            # counted before the weeks are dropped, so old weeks are not read as the latest
            if len(ps) >= min_w + 6 and used[-RECENT:].sum() < 2 * changepoint.MIN_SEGMENT:
                r.eligible = False
                r.reason = f"the second number is 0 in more than half of the last {RECENT} weeks"
                out.append(r)
                continue
            ps = [p for p, u in zip(ps, used, strict=True) if u]
            x, y = x[used], y[used]
        if len(ps) < min_w + 6:
            r.eligible, r.reason = False, "insufficient history"
            out.append(r)
            continue
        ratio = np.where(y != 0, x / np.where(y == 0, 1, y), np.nan)
        recent = slice(max(0, len(ps) - RECENT), len(ps))
        b = changepoint.last_break(ratio[recent])
        cut = (recent.start + b) if b is not None else len(ps) - 8
        cut = min(cut, len(ps) - 6)
        before = slice(max(0, cut - min_w), cut)
        xb, yb, xa, ya = x[before], y[before], x[cut:], y[cut:]
        r1 = float(stats.spearmanr(xb, yb).statistic)
        r2 = float(stats.spearmanr(xa, ya).statistic)

        # the relationship before the break, and whether the weeks after fit it: Chow's
        # predictive-failure F-test (allows for the fit's own uncertainty)
        def rss(xx: np.ndarray, yy: np.ndarray) -> float:
            f = stats.linregress(yy, xx)
            return float(np.sum((xx - (f.intercept + f.slope * yy)) ** 2))

        n1, n2 = len(xb), len(xa)
        rss1 = rss(xb, yb)
        rss_all = rss(np.concatenate([xb, xa]), np.concatenate([yb, ya]))
        chi = ((rss_all - rss1) / n2) / (rss1 / (n1 - 2)) if rss1 > 0 else 0.0
        # the break week was chosen from the data: pay for the choice (Bonferroni over the
        # candidate weeks); a relationship that didn't hold before can't break
        chosen = RECENT if b is not None else 1
        raw = float(stats.f.sf(chi, n2, n1 - 2))
        p = min(1.0, raw * chosen) if r1 > TOGETHER else 1.0
        said = cut
        if r.version.isdigit() and int(r.version) >= 6:
            # 6 (#240): the words' numbers at the date the item reports (the one it opened with)
            said = _reported(ps, cut, ctx.opened.get("|".join(r.series)))
            xb, yb = x[max(0, said - min_w) : said], y[max(0, said - min_w) : said]
            xa, ya = x[said:], y[said:]
            r1_said = float(stats.spearmanr(xb, yb).statistic)
            r2_said = float(stats.spearmanr(xa, ya).statistic)
        else:
            r1_said, r2_said = r1, r2
        if r.version == "1":  # the mean of the weekly ratios (freight per metre), kept
            mean_before = float(np.mean(xb[-12:] / yb[-12:]))
            mean_after = float(np.mean(xa / ya))
        else:  # 2 (#168): total over total, the 12 weeks before the break and the weeks since
            mean_before = float(np.sum(xb[-12:]) / np.sum(yb[-12:]))
            mean_after = float(np.sum(xa) / np.sum(ya))
        months = len(xa) * 7 / 30.4375
        per_month = (mean_after - mean_before) * float(np.sum(ya)) / months if months else 0.0
        r.window = (ps[cut], ps[-1])
        r.statistic = dec(chi)
        r.p_value = pval(p)
        r.effect = dec(r1 - r2)
        r.strong = (r1 - r2) >= STRONG_DROP and r1 >= 0.8
        r.slots = {
            "r_before": dec(r1_said),
            "r_after": dec(r2_said),
            "weeks_before": len(xb),
            "weeks_after": len(xa),
            "break": ps[cut].isoformat(),
            "ratio_before": dec(mean_before),
            "ratio_after": dec(mean_after),
            "ratio_change": dec((mean_after - mean_before) / mean_before if mean_before else None),
            "money_per_month": dec(per_month, places=PAISA) if per_month > 0 else None,
        }
        if r.version.isdigit() and int(r.version) >= 3:
            # 3: no date when no break was found; the weeks together measured, not the window
            r.slots["break"] = ps[cut].isoformat() if b is not None else None
            r.slots["from"] = ps[cut].isoformat()
            r.slots["weeks_together"] = (
                len(xb) if int(r.version) >= 5 else together_weeks(x[:cut], y[:cut], min_w)
            )
        r.params = {
            "min_weeks": min_w,
            "recent_weeks": RECENT,
            # version 4 (0.43.3) names the test the code runs; before, the older label stayed in
            # stored runs, so it is kept for them to replay as made
            "test": "Chow's predictive-failure F-test on the fit before the break"
            if r.version.isdigit() and int(r.version) >= 4
            else "χ² of residuals vs the fit before",
        }
        if per_month > 0:
            r.money = dec(per_month * 12, places=PAISA)
            r.money_basis = (
                f"12 months at the excess per month of {pair['a']} "
                f"over the old ratio to {pair['b']}"
            )
        out.append(r)
    return out, Coverage(BROKEN, "ran", sum(1 for r in out if r.eligible), len(out), "pairs")


def _reported(ps: list[dt.date], cut: int, opened: str | None) -> int:
    """The index of the week the item reports (version 6): the week it opened with, when it is
    carried and leaves at least 3 weeks on each side; else tonight's break."""
    if not opened:
        return cut
    day = dt.date.fromisoformat(opened)
    at = next((i for i, p in enumerate(ps) if p >= day), None)
    if at is None or at < 3 or len(ps) - at < 3:
        return cut
    return at


def together_weeks(x: np.ndarray, y: np.ndarray, least: int) -> int:
    """How many weeks before the break the two moved together: the longest stretch ending at the
    break whose rank r is at least `TOGETHER` (from `least` weeks, the test's own window, up to
    every week there is). The test's window when even that stretch didn't hold."""
    n = len(x)
    best = min(least, n)
    for k in range(least, n + 1):
        if float(stats.spearmanr(x[n - k :], y[n - k :]).statistic) >= TOGETHER:
            best = k
    return best


def _ranked(a: np.ndarray) -> np.ndarray:
    """Each row's ranks (ties averaged), centred: Spearman's r is the Pearson r of these."""
    r = np.asarray(stats.rankdata(a, axis=-1), dtype=float)
    out: np.ndarray = r - r.mean(axis=-1, keepdims=True)
    return out


def lead_test(
    x: np.ndarray,
    y: np.ndarray,
    rng: np.random.Generator,
    max_lag: int,
    min_weeks: int = 26,
    perms: int = PERMUTATIONS,
    changes: bool = True,
) -> tuple[int, float, float]:
    """Lead/lag version 2's test on two aligned weekly series of levels: the lead (weeks), its
    Spearman r and its permutation p. It reads the last 2 × `min_weeks` + `max_lag` week-to-week
    changes (`changes` False: as many levels, the old reading, kept for the simulation test).
    The best r over leads 1 to `max_lag` (ties: the shorter lead) against the best r of each of
    `perms` seeded shuffles of the leader's changes, so choosing the lead is paid for."""
    n = min_weeks * 2 + max_lag
    if changes:
        x, y = np.diff(x[-(n + 1) :]), np.diff(y[-(n + 1) :])
    else:
        x, y = x[-n:], y[-n:]
    rows = np.vstack([x, *(rng.permutation(x) for _ in range(perms))])
    best = np.full(rows.shape[0], -np.inf)
    lag = 0
    for k in range(1, max_lag + 1):
        a, b = _ranked(rows[:, :-k]), _ranked(y[k:])
        den = np.sqrt((a * a).sum(axis=1) * (b * b).sum())
        r = np.where(den > 0, (a @ b) / np.where(den > 0, den, 1), -np.inf)
        if r[0] > best[0]:
            lag = k
        best = np.maximum(best, r)
    if not np.isfinite(best[0]):
        return 0, float("nan"), 1.0
    p = (1 + int(np.sum(best[1:] >= best[0]))) / (perms + 1)
    return lag, float(best[0]), p


def lead_lag(ctx: Context) -> tuple[list[Result], Coverage]:
    pairs = _pairs(ctx, "leads")
    if not pairs:
        return [], Coverage(LEADLAG, "could_not_run", 0, 0, "pairs", needs="pair")
    cfg = ctx.config(LEADLAG)
    min_w, max_lag = int(cfg.get("min_weeks", 26)), int(cfg.get("max_lag_weeks", 8))
    out = []
    for pair in pairs:
        r = _result(ctx, LEADLAG, pair)
        ps, x, y = _aligned(ctx, pair["a"], pair["b"])
        v2 = r.version.isdigit() and int(r.version) >= 2
        if len(ps) < min_w + max_lag + (1 if v2 else 0):
            r.eligible, r.reason = False, "insufficient history"
            out.append(r)
            continue
        rng = ctx.rng(r.series[0] + "|" + r.series[1])
        if v2:  # 2 (10 Dec 2026): week-to-week changes, from one more week of levels
            levels = min(len(ps), min_w * 2 + max_lag + 1)
            lag, rbest, p = lead_test(x, y, rng, max_lag, min_w)
            r.window = (ps[-levels], ps[-1])
        else:  # 1: levels, kept so a run made by it replays as made
            x, y = x[-(min_w * 2 + max_lag) :], y[-(min_w * 2 + max_lag) :]

            def best(xx: np.ndarray, yy: np.ndarray = y) -> tuple[int, float]:
                got = []
                for lag in range(1, max_lag + 1):
                    got.append((lead_r(xx, yy, lag), -lag))
                rr, neg = max(got)
                return -neg, rr

            lag, rbest = best(x)
            null = [best(rng.permutation(x))[1] for _ in range(PERMUTATIONS)]
            p = (1 + sum(1 for v in null if v >= rbest)) / (PERMUTATIONS + 1)
            r.window = (ps[-len(x)], ps[-1])
        r.statistic, r.p_value, r.effect = dec(rbest), pval(p), dec(rbest)
        r.strong = rbest >= 0.6
        r.slots = {"lag_weeks": lag, "r": dec(rbest), "leader": pair["a"], "follower": pair["b"]}
        r.params = {
            "max_lag_weeks": max_lag,
            "permutations": PERMUTATIONS,
            "seed": "spec|date|pair",
        }
        if v2:
            r.params["reads"] = "week-to-week changes"
            r.params["night_p"] = str(LEADS_P)
        r.money_basis = "an insight: no money at stake"
        out.append(r)
    return out, Coverage(LEADLAG, "ran", sum(1 for r in out if r.eligible), len(out), "pairs")


register(Spec(BROKEN, BROKEN_VERSION, "Broken relationship", broken, needs=("pair",)))
register(
    Spec(
        LEADLAG,
        LEADLAG_VERSION,
        "Lead/lag",
        lead_lag,
        needs=("pair",),
        pool_from=("2", LEADS_POOL),  # version 2 tests in its own pool, 1 in the inside one
    )
)
