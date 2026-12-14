# SPDX-License-Identifier: Apache-2.0
"""Changepoint golden tests: a planted step fires (Measured; Assessed when only reconstructed
weeks carry it), with the step as money for a stock; its clean twin doesn't."""

from decimal import Decimal

import numpy as np

from othor.engine.detectors import common
from othor.engine.detectors.changepoint import run
from tests.detectors.synth import context, noise, points, spec, weeks

W = weeks(52)


def _stock(values, reconstructed=False):
    sp = spec(rec={"kind": "snapshot", "unit": "inr", "agg": "sum"})
    return context(sp, points("rec", "week", W, values, reconstructed=reconstructed))


def test_planted_step_fires_measured_with_the_step_as_money():
    x = 5_800_000 + noise(1, 52, 300_000)
    x[-11:] += 4_000_000  # steps up 11 weeks ago, held
    (r,), cov = run(_stock(x))
    assert r.eligible and float(r.p_value) < 1e-6 and r.strong and r.direction == "up"
    assert r.state_hint == "measured" and r.slots["weeks_held"] == 11
    assert r.window[0] == W[-11]
    step = float(np.mean(x[-11:]) - np.mean(x[-37:-11]))
    assert abs(float(r.money) - step) / step < 0.01
    assert cov.status == "ran" and cov.checked == 1


def test_reconstructed_weeks_only_give_assessed():
    x = 5_800_000 + noise(2, 52, 300_000)
    x[-11:] += 4_000_000
    (r,), _ = run(_stock(x, reconstructed=True))
    assert r.reconstructed_only and r.state_hint == "assessed"


def test_clean_twin_does_not_fire():
    for seed in range(10):
        (r,), _ = run(_stock(5_800_000 + noise(100 + seed, 52, 300_000)))
        assert float(r.p_value) > 0.001, seed


def test_a_flow_step_is_money_per_week_times_weeks_held():
    sp = spec(rev={"kind": "flow", "unit": "inr", "agg": "sum"})
    x = 1_000_000 + noise(3, 52, 50_000)
    x[-8:] -= 400_000
    (r,), _ = run(context(sp, points("rev", "week", W, x)))
    assert r.direction == "down" and r.slots["weeks_held"] == 8
    assert abs(float(r.money) - 400_000 * 8) / (400_000 * 8) < 0.05


def test_old_changes_and_short_history():
    sp = spec(rec={"kind": "snapshot", "unit": "inr", "agg": "sum"})
    x = 5_000_000 + noise(4, 52, 100_000)
    x[-40:] += 2_000_000  # 40 weeks ago: not open
    (r,), _ = run(context(sp, points("rec", "week", W, x)))
    # version 6 (0.43.3): the age the code tests (RECENT_WEEKS = 13), not the old "26 weeks"
    assert float(r.p_value) == 1 and r.reason == "the change is older than 13 weeks"
    assert r.version == "10" and common.RECENT_WEEKS == 13
    ctx = context(sp, points("rec", "week", W, x))
    ctx.versions = {"changepoint": "5"}  # a run made before replays as made
    (old,), _ = run(ctx)
    assert old.version == "5" and old.reason == "the change is older than 26 weeks"
    assert old.p_value == r.p_value
    (r,), cov = run(context(sp, points("rec", "week", weeks(3), [1, 2, 3])))
    assert not r.eligible and r.reason == "insufficient history" and cov.status == "could_not_run"
    assert Decimal(r.p_value or "1") == 1 or r.p_value is None


# A step in a number with no ₹ of its own (truck fill, stock in kg, a count) puts at risk the ₹ of
# the metric it names in `at_stake`, since the change (owner, 24 Nov 2026; as rising variance).
def _linked(link: bool):
    fill = {"kind": "flow", "unit": "percent", "agg": "avg"}
    if link:
        fill["at_stake"] = {"metric": "freight"}
    sp = spec(fill=fill, freight={"kind": "flow", "unit": "inr", "agg": "sum"})
    x = 0.82 + noise(5, 52, 0.01)
    x[-6:] -= 0.23  # truck fill drops from 82% to 59%, six weeks ago
    rupees = np.full(52, 300_000.0)
    return context(sp, points("fill", "week", W, x) + points("freight", "week", W, rupees))


def test_a_non_rupee_step_with_a_link_puts_its_linked_money_at_risk():
    """Since #138 (v3) the share the move says: 82% → 59% fill is 23 points of the whole."""
    (r,) = [x for x in run(_linked(True))[0] if x.metric == "fill"]
    assert r.direction == "down" and r.slots["weeks_held"] == 6
    move = abs(float(r.slots["after"]) - float(r.slots["before"]))
    assert abs(move - 0.23) < 0.01
    assert abs(float(r.money) - move * 300_000 * 6) < 2  # that share of freight since the change
    assert r.money_basis == (
        f"{common.share_text(move)} of freight at risk for fill since {W[-6].isoformat()}"
    )


def test_the_old_rule_put_the_whole_linked_money_at_risk():
    ctx = _linked(True)
    ctx.versions = {"changepoint": "2"}  # a run made with v2 (24 Nov to #138) replays with it
    (r,) = [x for x in run(ctx)[0] if x.metric == "fill"]
    assert abs(float(r.money) - 300_000 * 6) < 1  # the ₹ through freight since the change
    assert r.money_basis == f"freight at risk for fill since {W[-6].isoformat()}"


def test_a_non_rupee_step_without_a_link_has_no_money():
    (r,) = [x for x in run(_linked(False))[0] if x.metric == "fill"]
    assert r.direction == "down" and r.money is None and r.money_basis == ""


def test_the_at_risk_money_reads_as_at_risk():
    from othor.engine.sweep_text import money_tag

    f = {"detector": "changepoint", "money": "1800000", "money_basis": "freight at risk for x"}
    assert money_tag(f).endswith(" at risk")
    assert not money_tag({**f, "money_basis": "weekly step in rev × 8 weeks"}).endswith("risk")


# Version 7 (0.44, #238 item 5): weekly numbers carry over week to week (AR(1)). The clean twin
# with carry-over and no real step must fire about as often as the test says (1% at p < 0.01, the
# bar a finding opens at), and far less often than version 6 did on the same series.
def _ar(seed: int, n: int, phi: float, sd: float) -> np.ndarray:
    rng = np.random.default_rng(seed)
    e = rng.normal(0, sd * np.sqrt(1 - phi**2), n + 50)  # level noise sd, whatever φ
    x = np.zeros(n + 50)
    x[0] = rng.normal(0, sd)
    for i in range(1, n + 50):
        x[i] = phi * x[i - 1] + e[i]
    return x[50:]


def _alarms(phi: float, version: str, n: int = 1000) -> float:
    hits = 0
    for seed in range(n):
        x = 5_800_000 + _ar(70_000 + seed, 52, phi, 300_000)
        ctx = _stock(x)
        ctx.versions = {"changepoint": version}
        (r,), _ = run(ctx)
        hits += float(r.p_value) < 0.01
    return hits / n


def test_clean_twin_with_carry_over_fires_near_the_nominal_rate():
    for phi in (0.3, 0.6):
        v6, v7 = _alarms(phi, "6"), _alarms(phi, "7")
        assert v7 <= 0.025, (phi, v7)  # 1% nominal; 1,000 series (0.44: 1.7% and 1.5%)
        assert v6 >= 0.05 and v6 >= 4 * max(v7, 0.005), (phi, v6, v7)


def test_carry_over_is_read_from_the_residuals_around_the_levels():
    from othor.engine.detectors.changepoint import segments

    for phi in (0.0, 0.3, 0.6):
        got = [segments(_ar(900 + s, 52, phi, 1.0))[1] for s in range(60)]
        assert abs(float(np.mean(got)) - phi) < 0.12, (phi, float(np.mean(got)))
    x = 5_800_000 + _ar(5, 52, 0.6, 300_000)
    assert segments(x) == segments(x.copy())  # no random draws: the same series, the same φ


def test_a_step_through_carry_over_is_still_found_with_its_week():
    x = 5_800_000 + _ar(11, 52, 0.6, 300_000)
    x[-11:] += 1_800_000  # six level-noise sds, 11 weeks ago
    (r,), _ = run(_stock(x))
    assert r.version == "10" and r.window[0] == W[-11] and float(r.p_value) < 0.001
    assert 0.3 <= float(r.params["carry_over_phi"]) <= 0.9
    assert r.params["test"] == "Welch's t at effective sizes n·(1−φ)/(1+φ)"


def test_with_no_carry_over_the_test_is_welchs():
    from scipy import stats

    from othor.engine.detectors.changepoint import welch_ar

    a, b = noise(21, 9, 1.0) + 1.0, noise(22, 26, 2.0)
    got = welch_ar(a, b, 0.0)
    want = stats.ttest_ind(a, b, equal_var=False)
    assert abs(got["p"] - float(want.pvalue)) < 1e-12
    assert abs(got["t"] - float(want.statistic)) < 1e-12
    wide = welch_ar(a, b, 0.6)  # the same weeks, carrying over: fewer independent weeks
    assert wide["p"] > got["p"] and abs(wide["na"] - 9 * 0.4 / 1.6) < 1e-12


def test_a_run_made_by_version_6_replays_as_made():
    from scipy import stats

    x = 5_800_000 + _ar(31, 52, 0.6, 300_000)
    x[-9:] += 900_000
    ctx = _stock(x)
    ctx.versions = {"changepoint": "6"}
    (r,), _ = run(ctx)
    b = W.index(r.window[0])
    want = stats.ttest_ind(x[b:], x[max(0, b - 26) : b], equal_var=False)
    assert r.version == "6" and r.params["pen"] == "2·log(n)·σ²"
    assert "carry_over_phi" not in r.params
    assert abs(float(r.statistic) - float(want.statistic)) < 1e-5


def test_version_7_reads_before_from_the_level_before_the_split():
    """0.44 (#238 item 4): the before side is the segment before the split, at most 26 weeks; up
    to version 6 it was 26 weeks even across an earlier split, mixing an older level in."""
    x = 5_800_000 + noise(41, 52, 100_000)
    x[-26:] += 900_000  # a first step 26 weeks back ...
    x[-12:] += 900_000  # ... and the one tested, 12 weeks back
    (r,), _ = run(_stock(x))
    assert r.window[0] == W[-12] and r.params["before_from"] == W[-26].isoformat()
    assert abs(float(r.slots["before"]) - float(np.mean(x[-26:-12]))) < 1
    ctx = _stock(x)
    ctx.versions = {"changepoint": "6"}
    (old,), _ = run(ctx)
    assert abs(float(old.slots["before"]) - float(np.mean(x[-38:-12]))) < 1


# Version 9 (0.49.1, #297): a weekly number with a yearly swing hid its step. Versions 7 and 8 start
# φ at its bound, find no split, read φ high around one mean (the swing and the step persist) and
# stop there: p = 1. Version 9 also runs the loop from φ = 0 (version 6's split) and keeps the
# answer with the lower modified BIC (Zhang & Siegmund 2007). Seeded series, as in the issue: the
# swing at phase 0, the step for the last 6 weeks.
def _seasonal(seed: int, swing: float, step: float, phi: float = 0.0, phase0: bool = True):
    rng = np.random.default_rng(seed)
    if phi:
        e = rng.normal(0, np.sqrt(1 - phi**2), 102)
        x = np.zeros(102)
        x[0] = rng.normal(0, 1)
        for i in range(1, 102):
            x[i] = phi * x[i - 1] + e[i]
        x = x[50:]
    else:
        x = rng.normal(0, 1, 52)
    ph = rng.uniform(0, 2 * np.pi)
    x = x + swing * np.sin(2 * np.pi * np.arange(52) / 52 + (0.0 if phase0 else ph))
    if step:
        x[-6:] += step
    return 100 + x


def _count(x, version: str | None = None):
    sp = spec(rec={"kind": "snapshot", "unit": "count", "agg": "sum"})
    ctx = context(sp, points("rec", "week", W, x))
    if version:
        ctx.versions = {"changepoint": version}
    (r,), _ = run(ctx)
    return r


def _found_at_step(r) -> bool:
    return r.window[0] in (W[-7], W[-6], W[-5]) and float(r.p_value) < 0.01


def test_a_step_on_a_yearly_swing_is_found():
    # fixed seeds (40_001 is one of the ~8% a 5 sd step is still missed by: the power table below)
    for seed in (0, 2, 3, 4, 5, 6):
        x = _seasonal(40_000 + seed, 2.0, 5.0)
        r = _count(x)
        assert r.version == "10" and _found_at_step(r), (seed, r.window[0], r.p_value)


def test_an_r3_shaped_step_after_a_swing_is_found():
    """The quality check's paint maker (R3, 19 Oct): a yearly swing, then +61% for 6 weeks."""
    rng = np.random.default_rng(297)
    t = np.arange(52)
    x = 1_000_000 * (1 + 0.25 * np.sin(2 * np.pi * (t - 8) / 52)) + rng.normal(0, 60_000, 52)
    x[-6:] *= 1.61
    r = _count(x)
    assert r.window[0] == W[-6] and float(r.p_value) < 0.001 and r.direction == "up"
    assert r.params["split_from"] in ("no carry-over", "carry-over bound")


def test_power_on_a_yearly_swing_of_two_sds():
    """300 series a cell, as #297's table (version 8: 1 / 2 / 15%; version 6: 97 / 100 / 100%)."""
    gate = {3: 0.75, 5: 0.90, 8: 0.90}
    for k, want in gate.items():
        n = 300
        found = sum(
            _found_at_step(_count(_seasonal(30_000 + 100 * k + s, 2.0, k))) for s in range(n)
        )
        assert found / n >= want, (k, found / n)


def test_clean_twin_with_carry_over_stays_near_the_nominal_rate_in_version_9():
    """The written trade-off (owner, 5 Dec 2026, #297): version 9 finds steps on a yearly swing
    again, and on a strongly self-following number (φ 0.6) with no step it says "moved" more often
    than version 8 did. Gate: independent ≤ 1.5%, φ 0.3 ≤ 2.5%, φ 0.6 ≤ 4% (version 9 with the
    "new level" rule: 0.9 / 2.4 / 3.2%; version 8: 0.7 / 1.7 / 1.5%; version 6: 1.3 / 8.7 / 24.5%).
    The real fix is a year-over-year test with 2 years of weekly data (docs/04)."""
    got = {phi: _alarms(phi, "9") for phi in (0.0, 0.3, 0.6)}
    for phi, cap in ((0.0, 0.015), (0.3, 0.025), (0.6, 0.04)):
        assert got[phi] <= cap, (phi, got[phi])
    v6 = _alarms(0.6, "6")
    assert v6 >= 4 * got[0.6], (v6, got[0.6])


def test_seasonal_clean_twin_splits_no_more_often_than_version_6():
    for swing in (2.0, 4.0):
        for phi in (0.0, 0.3):
            n, hits = 1000, {"6": 0, "9": 0}
            for s in range(n):
                x = _seasonal(200_000 + 1000 * int(swing) + s, swing, 0.0, phi, phase0=False)
                for v in hits:
                    hits[v] += float(_count(x, v).p_value) < 0.01
            assert hits["9"] <= hits["6"], (swing, phi, hits)


def test_a_run_made_by_version_8_replays_as_made():
    x = _seasonal(40_000, 2.0, 5.0)
    old = _count(x, "8")
    assert old.version == "8" and float(old.p_value) == 1  # #297: no split, read as unchanged
    assert "split_from" not in (old.params or {})
    new = _count(x, "9")
    assert new.version == "9" and _found_at_step(new)


def test_version_9_is_deterministic():
    from othor.engine.detectors.changepoint import segments_v9

    x = _seasonal(40_002, 2.0, 5.0)
    assert segments_v9(x) == segments_v9(x.copy())


# The "new level, not a return" rule (version 9, owner 5 Dec 2026): the φ = 0 start's split is kept
# only when its last level lies outside the range the number already held in the window (by 1.96
# standard errors of the new level's mean); a move back to an earlier level keeps version 8's
# answer. The sample's North receivables over 60 days move among a few levels all year.
def _levels(last: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    lv = (0.0, 6.0, 0.0, 6.0, last)
    x = np.concatenate([np.full(n, v) for n, v in zip((12, 10, 10, 10, 10), lv, strict=True)])
    return 100 + x + rng.normal(0, 1, 52)


def test_a_return_to_an_earlier_level_is_not_a_new_step(monkeypatch):
    from othor.engine.detectors import changepoint as cp

    for seed in range(6):
        x = _levels(3.0, seed)  # back inside the 0–6 range it held all year, 10 weeks ago
        assert cp.returned(x, [12, 22, 32, 42, 52], 0.0)
        assert float(_count(x, "8").p_value) == 1 and float(_count(x, "9").p_value) == 1
    # without the rule the φ = 0 split would report it: the rule is what keeps it out
    monkeypatch.setattr(cp, "returned", lambda *a: False)
    r = _count(_levels(3.0, 0), "9")
    assert _found_at_step_10(r) and r.params["split_from"] == "no carry-over"


def _found_at_step_10(r) -> bool:
    return r.window[0] == W[-10] and float(r.p_value) < 0.01


def test_a_new_level_outside_the_years_range_is_found():
    from othor.engine.detectors.changepoint import returned

    for last in (12.0, -6.0):  # above and below the 0–6 range
        for seed in range(6):
            x = _levels(last, seed)
            assert not returned(x, [12, 22, 32, 42, 52], 0.0)
            r = _count(x, "9")
            assert _found_at_step_10(r), (last, seed, r.window[0], r.p_value)
            assert r.params["split_from"] == "no carry-over"
            assert "only to a new level" in r.params["split_choice"]
            assert float(_count(x, "8").p_value) >= 0.01  # version 8 missed it


def test_one_earlier_level_is_always_a_new_level():
    from othor.engine.detectors.changepoint import returned

    x = _levels(3.0, 0)
    assert not returned(x, [42, 52], 0.0) and not returned(x, [52], 0.0)
