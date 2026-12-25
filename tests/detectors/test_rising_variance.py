# SPDX-License-Identifier: Apache-2.0
"""Rising variance: daily spread that widens while the level holds fires, with a share of the
process's ₹ as money (#158); a steady twin doesn't; a moved level is left to the changepoint."""

import datetime as dt
from decimal import Decimal

import numpy as np
import pytest

from othor.engine import detect, sweep_text
from othor.engine.detectors.rising_variance import run
from othor.engine.store import Point
from othor.web import smaller_view, sweep_report
from tests.detectors.synth import RUN, context, days, noise, points, spec

D = days(140)


def _ctx(x, rev=None):
    sp = spec(
        lead={
            "kind": "flow",
            "unit": "days",
            "agg": "avg",
            "breakdowns": ["plant"],
            "at_stake": {"metric": "rev"},
        },
        rev={"kind": "flow", "unit": "inr", "agg": "sum", "breakdowns": ["plant"]},
    )
    sp["breakdowns"]["plant"] = {"name": "Plant"}
    pts = points("lead", "day", D, x, "plant", "Coimbatore")
    if rev is not None:
        pts += points("rev", "day", D, rev, "plant", "Coimbatore")
    return context(sp, pts)


def test_widening_spread_fires_with_money_at_stake():
    x = 4.1 + noise(1, 140, 0.4)
    x[-50:] = 4.1 + noise(2, 50, 1.2)  # widens 50 days ago, mean holds
    rev = np.full(140, 200_000.0)
    (r,), _ = run(_ctx(x, rev))
    assert float(r.p_value) < 1e-6 and r.strong
    start = dt.date.fromisoformat(r.slots["started"])
    assert RUN - dt.timedelta(days=56) <= start <= RUN - dt.timedelta(days=42)
    expect = 200_000.0 * (RUN - start).days
    linked = float(r.params["linked_money"])  # the flow since it widened (#158: a share of it)
    assert abs(linked - expect) / expect < 0.01
    assert abs(float(r.money) - linked * float(r.params["at_risk_fraction_used"])) < 1e-5 * linked


def test_steady_spread_does_not_fire():
    for seed in range(10):
        (r,), _ = run(_ctx(4.1 + noise(10 + seed, 140, 0.4)))
        assert float(r.p_value) > 0.001, seed


def test_a_level_that_moved_is_not_rising_variance():
    x = 4.1 + noise(3, 140, 0.4)
    x[-28:] = 6.0 + noise(4, 28, 1.2)
    (r,), _ = run(_ctx(x))
    assert float(r.p_value) == 1 and "level moved" in r.reason


def test_the_start_is_when_the_spread_widened_not_where_the_search_begins():
    """25 Nov 2026 (the Coimbatore date that moved): the start was always the first of the 8
    candidate weeks (run date − 8 weeks), because a quiet week passed once the wide weeks after it
    were pooled with it; so "from" slid a week every night, and a widening 30 days old read as 8
    weeks old. The start is the week that best splits narrow from wide."""
    for ago in (30, 40, 50):  # under 4 weeks old it is measured over the last 4 weeks
        for seed in (1, 5, 9):
            x = 4.1 + noise(seed, 140, 0.4)
            x[-ago:] = 4.1 + noise(seed + 1, ago, 1.2)
            (r,), _ = run(_ctx(x))
            began = RUN - dt.timedelta(days=ago)
            start = dt.date.fromisoformat(r.slots["started"])
            assert float(r.p_value) < 1e-4, (ago, seed)
            assert abs((start - began).days) <= 7, (ago, seed, start, began)


def test_a_young_widening_reports_its_own_start_not_the_test_window():
    """A widening under 4 weeks old is tested over the last 4 weeks, but its start (and the money
    since it) is the week it widened, not the window's first day."""
    x = 4.1 + noise(21, 140, 0.4)
    x[-16:] = 4.1 + noise(22, 16, 1.6)
    rev = np.full(140, 200_000.0)
    (r,), _ = run(_ctx(x, rev))
    assert float(r.p_value) < 1e-3
    start = dt.date.fromisoformat(r.slots["started"])
    assert abs((start - (RUN - dt.timedelta(days=16))).days) <= 7, start
    assert abs(float(r.params["linked_money"]) - 200_000.0 * (RUN - start).days) < 1


def test_a_run_made_with_version_1_replays_its_start():
    """#138: version 1 stays in the code for runs made with it (before 25 Nov): its start is the
    first candidate week whose spread, pooled with the weeks after it, is wide (here the search's
    first week), and its results say version 1."""
    x = 4.1 + noise(1, 140, 0.4)
    x[-30:] = 4.1 + noise(2, 30, 1.2)
    ctx = _ctx(x)
    (new,), _ = run(ctx)
    ctx.versions = {"rising_variance": "1"}
    (old,), _ = run(ctx)
    assert new.version == "5" and old.version == "1"
    first = RUN - dt.timedelta(weeks=8)
    assert old.slots["started"] == (first - dt.timedelta(days=first.weekday())).isoformat()
    assert new.slots["started"] != old.slots["started"]
    assert old.window[0].isoformat() == old.slots["started"]


def test_the_search_is_paid_for_even_when_the_last_4_weeks_are_tested():
    """Version 4 (0.44, 3 Dec 2026, owner): the ×8 for searching 8 weeks for the start applies
    always. A widening under 4 weeks old, or none found, is tested over the last 4 weeks;
    version 3 then skipped the ×8, so its p was 8 times too small. Version 3 replays as it was."""
    for seed, sd in ((21, 0.6), (23, 0.9)):
        x = 4.1 + noise(seed, 140, 0.4)
        x[-16:] = 4.1 + noise(seed + 1, 16, sd)  # young: the start found is under 4 weeks back
        ctx = _ctx(x)
        (new,), _ = run(ctx)
        ctx.versions = {"rising_variance": "3"}
        (old,), _ = run(ctx)
        assert new.version == "5" and old.version == "3"
        assert new.statistic == old.statistic
        assert abs(float(new.p_value) - 8 * float(old.p_value)) < 1e-9, (seed, new, old)
    # the second fired at the brief's bar under 3 (p ≈ 0.005); paying for the search, it doesn't
    assert float(old.p_value) < 0.01 <= float(new.p_value)


def test_a_steady_spread_with_no_start_found_pays_for_the_search_too():
    """No week found: the last 4 weeks are tested, and the search's ×8 still applies, so a quiet
    series fires about one time in a hundred at most, as the test promises."""
    fired = {"3": 0, "4": 0}
    for seed in range(200):
        ctx = _ctx(4.1 + noise(1000 + seed, 140, 0.4))
        for v in ("3", "4"):
            ctx.versions = {"rising_variance": v}
            (r,), _ = run(ctx)
            fired[v] += float(r.p_value) < 0.01
    assert fired["4"] <= fired["3"]
    assert fired["4"] <= 4, fired


# #306: a number that doesn't move, and one that starts moving after holding still
CONSTANTS = (0.0, 0.5, 1.0, 3.0, 4.7, 0.95, 0.1, 3.3)


@pytest.mark.parametrize("c", CONSTANTS)
def test_a_number_that_never_moves_is_no_test(c):
    """F was 0/0: written as infinite (p 1e-12, strong) for 0, 0.5, 1, 3 and 4.7; for 0.95, 0.1
    and 3.3 the variance is floating-point dust, not 0. Now neither has a p-value."""
    (r,), cov = run(_ctx(np.full(140, c)))
    assert r.eligible and r.p_value is None and r.statistic is None and not r.strong
    assert "holds still" in r.reason and cov.status == "ran"
    # it lists under Sweep's "Couldn't test", which says why on each row
    assert sweep_report._reason_words(r.as_json(), {}).startswith("No spread to compare")


@pytest.mark.parametrize("c", (0.95, 3.3, 100.0))
def test_floating_point_dust_is_not_movement(c):
    """Values that differ only in their last bits. `synth.points` rounds to 6 places, which
    would remove the dust, so the points are built here."""
    x = c * (1 + noise(7, 140, 1e-14))
    assert np.ptp(x) > 0
    ctx = context(
        spec(lead={"kind": "flow", "unit": "days", "agg": "avg"}),
        [
            Point("lead", "day", "", None, d, Decimal(repr(float(v))), False)
            for d, v in zip(D, x, strict=True)
        ],
    )
    (r,), _ = run(ctx)
    assert r.p_value is None and not r.strong


def test_flat_numbers_add_nothing_to_the_shared_pool():
    """Each was a p of 1e-12 in the night's Benjamini–Hochberg pool, which lowered the q of
    everything else; and it showed under Smaller changes."""
    sd = days(200)

    def night(flat):
        real = 5 + noise(3, 200, 0.3)
        real[-28:] = 5 + noise(4, 28, 0.47)
        series = {"real": real} | {f"calm{i}": 5 + noise(100 + i, 200, 0.3) for i in range(30)}
        series |= {f"flat{i}": np.full(200, 3.0) for i in range(flat)}
        sp = spec(**{k: {"unit": "days", "agg": "avg", "name": k} for k in series})
        pts = [p for k, v in series.items() for p in points(k, "day", sd, v)]
        got = detect.run(context(sp, pts)).results
        return sp, [r for r in got if r.detector == "rising_variance"], got

    _, without, _ = night(0)
    sp, with_flat, everything = night(5)
    flat = [r for r in with_flat if r.metric.startswith("flat")]
    assert len(flat) == 5 and all(r.p_value is None and r.q_value is None for r in flat)

    def q(rs):
        return Decimal(next(r for r in rs if r.metric == "real").q_value)

    assert q(with_flat) >= q(without)
    rows = smaller_view.select([r.as_json() for r in everything], sp, today=RUN)
    assert not any(row["finding"]["metric"].startswith("flat") for row in rows)


@pytest.mark.parametrize("level", (1.0, 0.95, 3.3, 4.7))
@pytest.mark.parametrize("ago", (16, 30, 50))
def test_a_widening_from_a_flat_start_is_found(level, ago):
    """It used to read F infinite, or crash writing it (0.95 and 3.3: a variance of dust under
    a real one). It is found, from the week the number first moved."""
    x = np.full(140, level)
    x[-ago:] = level * (1 + noise(2, ago, 0.04))
    (r,), _ = run(_ctx(x, np.full(140, 200_000.0)))
    assert float(r.p_value) < 1e-4 and r.strong and r.money is not None
    assert r.statistic is None and r.effect is None and float(r.slots["sd_prior"]) == 0
    began = RUN - dt.timedelta(days=ago)
    assert abs((dt.date.fromisoformat(r.slots["started"]) - began).days) <= 7


@pytest.mark.parametrize(
    ("moved", "why"),
    [
        ({-10: 0.96}, "only a few days moved"),
        ({-1: 0.96}, "stepped once"),
        ({-20: 0.96, -5: 0.97}, "only a few days moved"),
    ],
)
def test_an_odd_day_after_holding_still_is_not_a_widening(moved, why):
    x = np.full(140, 1.0)
    for i, v in moved.items():
        x[i] = v
    (r,), _ = run(_ctx(x))
    assert float(r.p_value) == 1 and not r.strong and why in r.reason


@pytest.mark.parametrize("ago", (10, 40))
def test_one_step_from_a_flat_start_is_not_a_widening(ago):
    x = np.full(140, 1.0)
    x[-ago:] = 0.95  # the level moved once and held: a changepoint's, not a spread
    (r,), _ = run(_ctx(x))
    assert r.p_value is None or float(r.p_value) == 1
    assert not r.strong


def test_version_4_still_replays_a_flat_number_as_it_was():
    ctx = _ctx(np.full(140, 1.0))
    ctx.versions = {"rising_variance": "4"}
    (r,), _ = run(ctx)
    assert r.version == "4" and r.p_value == "1E-12" and r.strong


def test_an_odd_day_long_before_does_not_date_the_widening():
    x = np.full(140, 1.0)
    x[-52] = 0.96
    x[-16:] = 1 + noise(2, 16, 0.04)
    (r,), _ = run(_ctx(x))
    assert float(r.p_value) < 1e-4
    began = RUN - dt.timedelta(days=16)
    assert abs((dt.date.fromisoformat(r.slots["started"]) - began).days) <= 7


def test_two_odd_days_far_apart_are_not_a_widening():
    """Neither window is flat, and F is about 3; but the finding would read "now all at 100%;
    before, all at 100%"."""
    x = np.full(140, 1.0)
    x[-70] = x[-5] = 0.96
    (r,), _ = run(_ctx(x))
    assert float(r.p_value) == 1 and not r.strong and "only a few days moved" in r.reason


def test_a_number_flat_at_0_that_starts_moving_is_a_level_that_moved():
    """The level held means within 10% of it, and 10% of 0 is 0: left to the changepoint."""
    x = np.zeros(140)
    x[-30:] = np.abs(noise(2, 30, 0.04))
    (r,), _ = run(_ctx(x))
    assert float(r.p_value) == 1 and not r.strong and "level moved" in r.reason


def test_the_line_says_one_number_before_a_flat_start():
    x = np.full(140, 4.0)
    x[-40:] = 4 * (1 + noise(2, 40, 0.08))
    (r,), _ = run(_ctx(x, np.full(140, 1_000_000.0)))
    sp = {"metrics": {"lead": {"name": "Dispatch time", "unit": "days"}}}
    line = sweep_text.words({**r.as_json(), "status": "open"}, sp)["line"]
    assert line.endswith("; before, all at 4 days."), line
