# SPDX-License-Identifier: Apache-2.0
"""Changepoint (docs/04 §3, detector 2): the week the baseline moved.

PELT (ruptures, model l2) on the last 52 weekly points with a BIC-like penalty, 2·log n·σ²,
where σ is the noise of week-to-week differences (MAD). The most recent break that has held at
least 4 weeks, and is at most 13 weeks old (`common.RECENT_WEEKS`), is confirmed by Welch's
two-sample test, before vs after. Snapshot metrics use their daily points rolled to week ends,
back-filled weeks included; a change seen only on reconstructed weeks is Assessed, never
Measured.

Money: for a stock (a snapshot, or a share of stocks) or an average (₹ per order, version 10)
the step in ₹ of its ₹ part; for a flow, the step × the weeks it has held. A number with no ₹
part puts at risk the share of its `at_stake` ₹ since the change that the size of the step
says, capped (`common.at_stake_of_change`); for a stock (a snapshot) with no ₹ part, the size is
how far the new level sits outside the usual range before the change (mean ± 2 sd), none inside
it (#158, version 4).

Version 7 (0.44, #238 item 5, owner 2 Dec 2026): weekly business numbers carry over week to week
(AR(1)), and versions up to 6 read every week as independent, so a series with no real step "moved"
far more often than the test said (false alarms at p < 0.01: 1.5% on independent noise, 8.7% at
a carry-over φ of 0.3, 24.5% at 0.6; docs/04). Version 7, after Lund et al. (2007) and Robbins
et al. (2011):
  - φ, the series' lag-1 carry-over, is read from the residuals around the fitted segment levels
    (pairs of neighbouring weeks inside one segment), robustly: the Gnanadesikan–Kettenring
    correlation with MAD scales, φ = (S₊² − S₋²)/(S₊² + S₋²), S± = MAD(eₜ ± eₜ₋₁), clipped to
    [0, 0.9] (`carry_over`);
  - the penalty is scaled to the long-run variance: 2·log n·σ_lr², σ_lr² = σₓ²·(1+φ)/(1−φ), where
    σₓ² = σ²/(1−φ) is the level noise (σ, from week-to-week differences as before, reads only
    σₓ²·(1−φ) when weeks carry over), so σ_lr² = σ²·(1+φ)/(1−φ)²;
  - φ and the segments are found together, from the top: φ starts at the bound (0.9, the fewest
    splits), then segments → φ → segments, until the segments repeat (at most `PASSES` passes).
    Started from 0 instead, the first fit splits the carry-over into steps and φ reads too low;
  - the test is Welch's, each side's size taken at its effective size n·(1−φ)/(1+φ), the degrees
    of freedom by Welch–Satterthwaite from those sizes (each side at least 1). At φ = 0 it is
    Welch's test exactly;
  - the before side (the test, the "before" level and the ₹ step) is the segment before the split,
    at most 26 weeks: up to 6 it was 26 weeks even across an earlier split, mixing an older level
    into "before".
Version 8 (0.48, #289): a share's money is the step of its ₹ numerator, the first ₹ part in the
formula's own order (`common.inr_component`); up to 7 it was the first ₹ part by name, so the
share of receivables over 60 days took its money from all open receivables (its denominator).
Version 9 (0.49.1, #297, owner 5 Dec 2026): a weekly number with a yearly swing hid its step.
Versions 7 and 8 start φ at its bound, find no split, read φ high around one mean (the swing and
the step itself persist: 0.76 and 0.85 on R3's East primary) and stop there, so the step read
as "no change" (p = 1). Version 9 runs the version 7 loop from two starts, φ at the bound (version
7) and φ = 0 (the first pass is version 6's split), and keeps the settled answer with the lower
modified BIC of Zhang & Siegmund (2007, Biometrics 63): (n−1)·log σ̂ᵤ² + 3·log n per break +
Σ log(nᵢ/n) over the segments, σ̂ᵤ² the mean square of uₜ = eₜ − φ·eₜ₋₁, eₜ each week minus its
segment's mean, φ the answer's own; a tie keeps the version 7 answer. The φ = 0 answer is kept
only to a new level: when its last level lies inside the range of the earlier segments' levels by
more than 1.96 standard errors of its own mean (`RETURN_Z`, its weeks at the test's effective
size), the number went back to a level it already held in the window and version 8's answer stands
(`returned`, `segments_v9`). Then the same test. Seeded simulation through the detector (p < 0.01):
                                                        version 6     version 8     version 9
  false alarms, independent / φ 0.3 / φ 0.6           1.3/8.7/24.5   0.7/1.7/1.5   0.9/2.4/3.2%
  step at its week, yearly swing 2 sd, step 3/5/8 sd    97/100/100     1/2/15       80/92/95%
  the same, no swing                                    95/100/100     87/98/99     87/98/99%
  the same, swing 4 sd                                  96/100/100     0/0/0        3/65/86%
  swing, no step, swing 2/4 sd (φ 0.3)                44/61 (51/67)  0.3/0 (0.5/0) 20/7 (11/2)%
The trade-off, written and accepted by the owner (5 Dec 2026): on a strongly self-following number
with no step (φ 0.6) version 9 says "moved" in 3.2% of series against 1.5% for version 8 (gate
≤ 4%; version 6: 24.5%), and a number moving among a few levels can still read a move just past
its old range as a step ("it is fine to show a false alarm sometimes"). Its cost: a step back to a
level the number already held this year, or one smaller than its swing, is found only through
version 8's split (swing 4 sd, step 3 sd: 3%). Fifty-two weeks can't tell slow drift, a yearly
swing and a few level moves apart; the real fix is a year-over-year step test once 2 years of
weekly points exist.
Version 11 (#539, owner 29 Dec 2026): a duration's step smaller than half a day (days) or half an
hour (hours) puts none of its linked ₹ at risk (`common.too_small`). From a level near 0 a move of
minutes is a large share of where it was (0.17 → 0.33 days to get paid: +95%, half of all
collections). And a spread's step (the standard deviation of a number) is sized as rising variance
sizes it: the extra spread as a share of the number's own level before the step
(`common.spread_level`), none when it narrows. Read as a share of the old spread, a doubling was
always half of the linked ₹ (Coimbatore's dispatch times, ₹3.36 Cr). Money from a ₹ part of
the number's own (DSO) is that ₹'s step, as before.
No random draws: the same series gives the same split, φ and p. Versions up to 8 stay in the code;
a run replays as the version it was made with (`Context.versions`).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
from scipy import stats

from othor.engine.detectors import common
from othor.engine.detectors.base import (
    PAISA,
    Context,
    Coverage,
    Result,
    Series,
    Spec,
    dec,
    pval,
    register,
)

NAME = "changepoint"
# 1: a non-₹ step has no money; 2: it puts its at_stake ₹ at risk in full (24 Nov 2026); 3: only
# the share of it the size of the step says, capped, none on a step the way its goals want (#138,
# 25 Nov 2026); 4: those goals read where the compiled spec keeps them (`forecast.goals`): 3 read
# them at the spec's top level, where no compiled spec has any, so it priced every step (#152,
# 26 Nov 2026), and a stock's step puts at risk only how far it went outside its usual range
# (#158, 26 Nov 2026); 5: the number's good direction (Business Model 2.8, 0.40): a step the
# good way puts nothing at risk and is good news, the ₹ step too; leaving a range puts at risk
# only the part outside it, coming back is good news; a watched number's step has no money; 6
# (0.43.3): a change too old to be open is said to be older than `common.RECENT_WEEKS` (13), the
# age the code tests, not "26 weeks"; 7 (0.44, #238): weeks that carry over (AR(1)) are allowed
# for in the split and the test (above); 8 (0.48, #289): a share's money from its ₹ numerator; 9
# (0.49.1, #297): the split from two starts, chosen by the modified BIC, to a new level only
# (above); 10 (#397, 14 Dec 2026): an average (₹ per order) moves by its step, never step × weeks
# held ("Up $39K" for a $3.6K step in average order value). The earlier versions stay in the
# code: a run replays as the version it was made with (`Context.versions`)
VERSION = "11"
WINDOW = 52
MIN_SEGMENT = 4
STRONG_SIGMAS = 3.0
STRONG_EFFECT = 0.2
BEFORE_WEEKS = WINDOW // 2  # the test's before side: up to 26 unmasked weeks before the split
PHI_MAX = 0.9  # the bound on carry-over (version 7)
PASSES = 8  # segments ↔ φ passes at most (version 7); the sample settles in 2–3


def _sigma(x: np.ndarray) -> float:
    d = np.diff(x)
    mad = float(np.median(np.abs(d - np.median(d)))) if len(d) else 0.0
    return 1.4826 * mad / np.sqrt(2) if mad > 0 else float(np.std(d) / np.sqrt(2) or 1e-9)


def _pelt(x: np.ndarray, pen: float) -> list[int]:
    import ruptures as rpt

    bkps = rpt.Pelt(model="l2", min_size=MIN_SEGMENT, jump=1).fit(x.reshape(-1, 1)).predict(pen=pen)
    return [int(b) for b in bkps]


def _last(bkps: list[int], n: int) -> int | None:
    starts = [b for b in bkps[:-1] if MIN_SEGMENT <= b <= n - MIN_SEGMENT]
    return starts[-1] if starts else None


def last_break(x: np.ndarray) -> int | None:
    """Index where the last segment starts, if PELT finds one with ≥ MIN_SEGMENT points
    on both sides (versions up to 6, and the broken relationship's ratio)."""
    n = len(x)
    if n < 2 * MIN_SEGMENT:
        return None
    sigma = _sigma(x)
    return _last(_pelt(x, 2 * np.log(n) * sigma**2), n)


def carry_over(x: np.ndarray, bkps: list[int]) -> float:
    """φ, the lag-1 carry-over of the residuals around the segment levels (version 7): neighbouring
    weeks inside one segment, the Gnanadesikan–Kettenring correlation with MAD scales (robust to
    an odd week), clipped to [0, PHI_MAX]."""
    now: list[float] = []
    prev: list[float] = []
    start = 0
    for end in bkps:
        e = x[start:end] - float(np.mean(x[start:end]))
        now.extend(e[1:])
        prev.extend(e[:-1])
        start = end
    if len(now) < 3:
        return 0.0
    a, b = np.asarray(now), np.asarray(prev)

    def mad2(v: np.ndarray) -> float:
        return float(np.median(np.abs(v - np.median(v)))) ** 2

    plus, minus = mad2(a + b), mad2(a - b)
    if plus + minus <= 0:
        return 0.0
    return float(np.clip((plus - minus) / (plus + minus), 0.0, PHI_MAX))


def long_run_pen(n: int, sigma: float, phi: float) -> float:
    """2·log n·σ_lr², σ_lr² = σ²·(1+φ)/(1−φ)² (σ from week-to-week differences; version 7)."""
    return float(2 * np.log(n) * sigma**2 * (1 + phi) / (1 - phi) ** 2)


def segments(x: np.ndarray) -> tuple[list[int], float]:
    """The segments and φ found together (version 7): from φ at its bound, segments → φ →
    segments until the segments repeat, at most PASSES passes. Deterministic."""
    n = len(x)
    sigma = _sigma(x)
    phi, bkps = PHI_MAX, [n]
    seen: list[int] | None = None
    for _ in range(PASSES):
        bkps = _pelt(x, long_run_pen(n, sigma, phi))
        if bkps == seen:
            break
        seen = bkps
        phi = carry_over(x, bkps)
    return bkps, phi


def _loop(x: np.ndarray, phi0: float) -> tuple[list[int], float]:
    """Version 7's segments → φ → segments loop from a given start φ (version 9 runs it from 0)."""
    n = len(x)
    sigma = _sigma(x)
    phi, bkps = phi0, [n]
    seen: list[int] | None = None
    for _ in range(PASSES):
        bkps = _pelt(x, long_run_pen(n, sigma, phi))
        if bkps == seen:
            break
        seen = bkps
        phi = carry_over(x, bkps)
    return bkps, phi


def mbic(x: np.ndarray, bkps: list[int], phi: float) -> float:
    """The modified BIC of Zhang & Siegmund (2007) on the AR(1) conditional likelihood around the
    segment means (version 9): (n−1)·log σ̂ᵤ² + 3·log n per break + Σ log(nᵢ/n)."""
    n = len(x)
    e = np.empty(n, dtype=float)
    start = 0
    for end in bkps:
        e[start:end] = x[start:end] - float(np.mean(x[start:end]))
        start = end
    u = e[1:] - phi * e[:-1]
    s2 = max(float(u @ u) / (n - 1), 1e-300)
    lens = np.diff([0, *bkps]).astype(float)
    return float(
        (n - 1) * np.log(s2) + 3 * np.log(n) * (len(bkps) - 1) + float(np.sum(np.log(lens / n)))
    )


SPLIT_FROM = ("carry-over bound", "no carry-over")  # version 9's two starts, as provenance says


RETURN_Z = 1.96  # how sure "back to an earlier level" must be (two-sided 95%; version 9)


def returned(x: np.ndarray, bkps: list[int], phi: float) -> bool:
    """The last segment's level sits inside the range of the earlier segments' levels by more
    than RETURN_Z standard errors of its own mean (its weeks at their effective size
    n·(1−φ)/(1+φ), as in `welch_ar`): the number went back to a level it already held in the
    window, not to a new one. With one earlier level every move is to a new level (version 9)."""
    if len(bkps) < 3:
        return False
    levels = [float(np.mean(x[a:e])) for a, e in zip([0, *bkps[:-1]], bkps, strict=True)]
    after = x[bkps[-2] :]
    neff = max(len(after) * (1 - phi) / (1 + phi), 1.0)
    se = float(np.sqrt(np.var(after, ddof=1) / neff))
    lo, hi = min(levels[:-1]), max(levels[:-1])
    return lo + RETURN_Z * se < levels[-1] < hi - RETURN_Z * se


def segments_v9(x: np.ndarray) -> tuple[list[int], float, str]:
    """The segments and φ from two starts (version 9, #297): the version 7 loop from φ at its
    bound and from φ = 0; the φ = 0 answer is kept when its modified BIC is lower and its last
    level is a new one, not a return to an earlier level (`returned`); otherwise the bound's
    answer stands, as in version 8. Deterministic."""
    top = segments(x)
    zero = _loop(x, 0.0)
    if mbic(x, *zero) < mbic(x, *top) - 1e-9 and not returned(x, *zero):
        return zero[0], zero[1], SPLIT_FROM[1]
    return top[0], top[1], SPLIT_FROM[0]


def welch_ar(after: np.ndarray, before: np.ndarray, phi: float) -> dict[str, float]:
    """Welch's test with each side at its effective size n·(1−φ)/(1+φ) (version 7): the
    statistic, the two-sided p and the degrees of freedom (Welch–Satterthwaite on the effective
    sizes, each side's at least 1)."""
    k = (1 - phi) / (1 + phi)
    na, nb = len(after) * k, len(before) * k
    va, vb = float(np.var(after, ddof=1)), float(np.var(before, ddof=1))
    ua, ub = va / na, vb / nb
    se2 = ua + ub
    delta = float(np.mean(after) - np.mean(before))
    if se2 <= 0:
        return {"t": 0.0, "p": 1.0 if delta == 0 else 0.0, "df": 0.0, "na": na, "nb": nb}
    t = delta / float(np.sqrt(se2))
    df = se2**2 / (ua**2 / max(na - 1, 1.0) + ub**2 / max(nb - 1, 1.0))
    p = float(2 * stats.t.sf(abs(t), df))
    return {"t": t, "p": p, "df": float(df), "na": na, "nb": nb}


def test_series(ctx: Context, s: Series) -> Result | None:
    vals = common.masked(ctx, s)
    ok = np.isfinite(vals)
    periods = [p for p, k in zip(s.periods, ok, strict=True) if k][-WINDOW:]
    x = vals[ok][-WINDOW:]
    recon = [r for r, k in zip(s.reconstructed, ok, strict=True) if k][-WINDOW:]
    base = Result(
        detector=NAME,
        version=ctx.version(NAME, VERSION),
        series=[s.id],
        metric=s.metric,
        breakdown=s.breakdown,
        breakdown_value=s.breakdown_value,
        window=(periods[0], periods[-1]) if periods else (ctx.run_date, ctx.run_date),
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="none",
        money=None,
        money_basis="",
        family=common.family(ctx, s.metric),
    )
    days = (periods[-1] - periods[0]).days + 7 if periods else 0
    if len(x) < 8 or days < int(ctx.config(NAME).get("min_days", 28)):
        base.eligible, base.reason = False, "insufficient history"
        return base
    v7 = base.version.isdigit() and int(base.version) >= 7
    v9 = v7 and int(base.version) >= 9
    phi, prev, start = 0.0, 0, ""
    if v7:  # 0.44 (#238): split and test allow for weeks that carry over
        b, prev, phi, start = _split(x, two_starts=v9)  # len(x) ≥ 8 = 2·MIN_SEGMENT here
    else:
        b = last_break(x)
    if b is None:
        base.p_value, base.statistic = pval(1.0), dec(0.0)
        return base
    # the before side: up to 26 weeks; from version 7 not past the split before (its own level)
    lo = max(prev, b - BEFORE_WEEKS)
    before, after = x[lo:b], x[b:]
    tested = welch_ar(after, before, phi) if v7 else None
    if tested is None:  # versions up to 6: Welch's test, every week independent
        t = stats.ttest_ind(after, before, equal_var=False)
        t_stat, p_raw = float(t.statistic), float(t.pvalue)
    else:
        t_stat, p_raw = tested["t"], tested["p"]
    delta = float(np.mean(after) - np.mean(before))
    mean_before = float(np.mean(before))
    effect = delta / abs(mean_before) if mean_before else 0.0
    change = periods[b]
    open_ = common.weeks_between(change, ctx.run_date) <= common.RECENT_WEEKS
    sigma = _sigma(x)
    base.window = (change, periods[-1])
    base.statistic = dec(t_stat)
    base.p_value = pval(p_raw if open_ else 1.0)
    base.effect = dec(effect)
    base.direction = "up" if delta > 0 else "down"
    base.strong = abs(delta) >= STRONG_SIGMAS * sigma and abs(effect) >= STRONG_EFFECT
    base.reconstructed_only = all(recon[max(0, b - 4) : b + 4])
    base.state_hint = "assessed" if base.reconstructed_only else "measured"
    held = len(after)
    base.params = {"pen": "2·log(n)·σ²", "window_weeks": WINDOW, "min_segment": MIN_SEGMENT}
    if tested is not None:  # version 7: what the split and the test allowed for
        base.params = {
            "pen": "2·log(n)·σ²·(1+φ)/(1−φ)²",
            "window_weeks": WINDOW,
            "min_segment": MIN_SEGMENT,
            "before_weeks": BEFORE_WEEKS,
            "before_from": periods[lo].isoformat(),
            "test": "Welch's t at effective sizes n·(1−φ)/(1+φ)",
            "carry_over_phi": dec(phi),
            "effective_weeks_before": dec(tested["nb"]),
            "effective_weeks_after": dec(tested["na"]),
            "degrees_of_freedom": dec(tested["df"]),
        }
        if v9:  # version 9 (#297): which start the split came from, and how it was chosen
            base.params["split_from"] = start
            base.params["split_choice"] = (
                "lower modified BIC (Zhang–Siegmund) of two starts; "
                "the no-carry-over start only to a new level"
            )
    base.slots = {
        "before": dec(mean_before),
        "after": dec(float(np.mean(after))),
        "delta": dec(delta),
        "change_week": change.isoformat(),  # the text's date: the same on any history
        "weeks_held": held,
        "unit": common.unit(ctx, s.metric),
    }
    # the day itself, only where real daily points place it (evidence, not the text: P15)
    day = _refine(ctx, s, change, mean_before, float(np.mean(after)))
    if day is not None:
        base.slots["change_date"] = day.isoformat()
    if not open_:
        v = base.version
        # version 6 (0.43.3): the words say the age the code tests (RECENT_WEEKS); before, the
        # older "26 weeks" stayed in stored runs, so it is kept for them to replay as made
        weeks = common.RECENT_WEEKS if v.isdigit() and int(v) >= 6 else 26
        base.reason = f"the change is older than {weeks} weeks"
    base.money, base.money_basis = _money(
        ctx, s, (lo, b), periods, held, (mean_before, float(np.mean(after))), base, before
    )
    return base


def _split(x: np.ndarray, *, two_starts: bool = False) -> tuple[int | None, int, float, str]:
    """The last split, where the segment before it starts (0 when none), φ (version 7), and the
    start it came from (version 9: two starts; versions 7 and 8: the bound's, "")."""
    if two_starts:
        bkps, phi, start = segments_v9(x)
    else:
        (bkps, phi), start = segments(x), ""
    b = _last(bkps, len(x))
    prev = max((k for k in bkps if b is not None and k < b), default=0)
    return b, prev, phi, start


def _refine(ctx: Context, s: Series, week: dt.date, before: float, after: float) -> dt.date | None:
    """The first day the daily points crossed the midpoint, when real daily points exist."""
    d = ctx.series.get(s.metric, "day", s.breakdown, s.breakdown_value)
    if d is None:
        return None
    mid = (before + after) / 2
    up = after > before
    lo, hi = week - dt.timedelta(days=7), week + dt.timedelta(days=13)
    days = [(p, v) for p, v in zip(d.periods, d.values, strict=True) if lo <= p <= hi]
    # keep only real daily runs of points (back-filled Sundays can't place a day)
    if len(days) < 7:
        return None
    for p, v in days:
        if np.isfinite(v) and ((v >= mid) if up else (v <= mid)):
            return p
    return None


def _money(
    ctx: Context,
    s: Series,
    sides: tuple[int, int],
    periods: list[dt.date],
    held: int,
    levels: tuple[float, float],
    res: Result,
    before_vals: np.ndarray,
) -> tuple[str | None, str]:
    lo, b = sides
    v = ctx.version(NAME, VERSION)
    # version 8 (#289, 0.48): a share's ₹ part is its numerator, in the formula's own order
    rupee = common.inr_component(ctx, s.metric, in_formula_order=v.isdigit() and int(v) >= 8)
    setting = common.direction(ctx, s.metric) if v.isdigit() and int(v) >= 5 else None
    if rupee is None:
        # no ₹ of its own (truck fill, stock in kg, a count): the ₹ through the metric it names in
        # `at_stake` since the change is at risk (owner, 24 Nov 2026), since v3 only the share of
        # it the size of the move says, capped (#138, 25 Nov 2026); no link, no money
        if v == "1":
            return None, ""
        change = periods[b]
        least = common.too_small(common.unit(ctx, s.metric), *levels)
        if v.isdigit() and int(v) >= 11 and least is not None:  # version 11 (#539)
            res.params = {**res.params, "at_risk_too_small": least}
            return None, ""
        # version 3 read goals where a compiled spec has none (#152): kept for replay
        goals = list(ctx.spec.get("goals") or []) if v == "3" else None
        measure, gap_params = None, {}
        ranged = setting is not None and setting["way"] == "range"
        if v not in ("2", "3") and common.is_snapshot(ctx, s.metric) and not ranged:
            # a stock (#158): from where it was by how far it went outside its usual range
            low, high = common.usual_range(before_vals)
            gap = common.outside(levels[1], low, high)
            levels = (levels[0], levels[0] + gap if levels[1] > levels[0] else levels[0] - gap)
            measure = "outside_usual_range"
            gap_params = {"usual_low": dec(low), "usual_high": dec(high)}
        level = None
        if v.isdigit() and int(v) >= 11 and (setting is None or setting["way"] == "down"):
            level = common.spread_level(ctx, s, periods[lo:b])
        if level is not None and (setting is None or levels[1] > levels[0]):
            # a spread's step, as rising variance sizes it: the extra spread against the level
            levels = (level, level + max(0.0, levels[1] - levels[0]))
            measure, gap_params = "spread", {"spread_level": dec(level)}
        got, basis, params = common.at_stake_of_change(
            ctx,
            s,
            change,
            periods[-1] + dt.timedelta(days=7),
            *levels,
            scaled=v != "2",
            goals=goals,
            measure=measure,
            setting=setting,
        )
        params = {**params, **gap_params} if params else params
        res.params = {**res.params, **params}
        if setting is not None:
            _read(res, setting, params)
        if params.get("at_risk_scaling") == "from_zero":
            # the money can't be sized: still reported, and the finding says so (owner, 25 Nov)
            res.slots["money_unsized"] = True
        if got is None:
            return None, basis
        return dec(got, places=PAISA), basis
    src = s if rupee == s.metric else ctx.series.get(rupee, s.grain, s.breakdown, s.breakdown_value)
    if src is None:
        return None, ""
    vals = {p: v for p, v in zip(src.periods, src.values, strict=True) if np.isfinite(v)}
    change = periods[b]
    before = [vals[p] for p in periods[lo:b] if p in vals]
    after = [vals[p] for p in periods[b:] if p in vals]
    if not before or not after:
        return None, ""
    step = abs(float(np.mean(after)) - float(np.mean(before)))
    if common.is_snapshot(ctx, rupee) or (
        v.isdigit() and int(v) >= 10 and common.is_average(ctx, rupee)
    ):
        amount, basis = step, f"step in {rupee} from {change.isoformat()}"
    else:
        amount, basis = (
            step * held,
            f"weekly step in {rupee} × {held} weeks since {change.isoformat()}",
        )
    if setting is not None:  # version 5 (0.40): read by the number's good direction
        return _rupee(res, setting, levels, amount, basis, shown=rupee == s.metric)
    return dec(amount, places=PAISA), basis


def _rupee(
    res: Result,
    d: dict[str, Any],
    levels: tuple[float, float],
    amount: float,
    basis: str,
    *,
    shown: bool,
) -> tuple[str | None, str]:
    """A ₹ step read by the number's good direction (version 5): the good way is good news with
    no money at risk (its ₹ step shown when the number is the ₹ itself); leaving a range puts
    at risk the share of the step outside it; a watched number's step has no money."""
    before, after = levels
    way = "up" if after > before else "down"
    params: dict[str, Any] = {"good_when": d["way"], "good_when_from": d["from"]}
    money: str | None = None
    if d["way"] == "watch":
        params["at_risk_direction"] = f"watched: {way}, by {common.said(d)}"
        common.moved(params, amount)
    elif d["way"] in ("up", "down"):
        if way == d["way"]:
            params["at_risk_direction"] = f"good: {way}, as {common.said(d)} wants"
            common.moved(params, amount)
            if shown:
                res.slots["good_step"] = dec(amount, places=PAISA)
        else:
            params["at_risk_direction"] = f"bad: {way}, against {common.said(d)}"
            money = dec(amount, places=PAISA)
    else:
        lo, hi = d["low"], d["high"]
        params |= {"good_low": dec(lo), "good_high": dec(hi)}
        gap = common.outside(after, lo, hi)
        if gap > 0:
            share = min(1.0, gap / abs(after - before)) if after != before else 1.0
            params["at_risk_direction"] = f"bad: {'above' if after > hi else 'below'} its range"
            params["at_risk_measure"] = "outside_its_range"
            params["at_risk_fraction_used"] = dec(share)
            money = dec(amount * share, places=PAISA)
            basis = f"{basis}: the part outside its range at risk"
        elif common.outside(before, lo, hi) > 0:
            params["at_risk_direction"] = "good: back inside its range"
            common.moved(params, amount)
        else:
            params["at_risk_direction"] = "inside its range"
    res.params = {**res.params, **params}
    _read(res, d, params)
    return money, basis if money is not None else ""


def _read(res: Result, d: dict[str, Any], params: dict[str, Any]) -> None:
    """The step's reading for its words and money tag (version 5): good news, a watched move, or
    a range it left; nothing for a step against the good way (it reads as before)."""
    said = str(params.get("at_risk_direction") or "")
    if d["way"] == "range":
        res.slots["good_low"], res.slots["good_high"] = dec(d["low"]), dec(d["high"])
    if said.startswith("good"):
        res.slots["good_news"] = True
    elif said.startswith("watched"):
        res.slots["watch"] = True
    elif said.startswith("bad: above") or said.startswith("bad: below"):
        res.slots["outside_range"] = "above" if "above" in said else "below"


def run(ctx: Context) -> tuple[list[Result], Coverage]:
    results = []
    cands = common.candidates(ctx, "week")
    for s in cands:
        r = test_series(ctx, s)
        if r is not None:
            results.append(r)
    eligible = sum(1 for r in results if r.eligible)
    status = "ran" if eligible == len(results) else ("partly" if eligible else "could_not_run")
    return results, Coverage(NAME, status, eligible, len(results), "series")


register(Spec(NAME, VERSION, "Changepoint", run))
