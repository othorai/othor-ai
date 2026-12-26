# SPDX-License-Identifier: Apache-2.0
"""#158 (owner, 26 Nov 2026, option a): a spread that widened and a stock that stepped put at risk
only the share of their linked ₹ that the gap to normal says, capped at half as #138 does for
steps; never a plant's whole sales.

- A spread (rising variance 3): the gap is the extra spread, the standard deviation since it
  widened less the usual one, read against the level that held (in points of the whole for a
  share; else as a share of the level). ABG: Nashik's first-pass QC spread put all of Nashik's
  sales since 12 Oct at risk (₹4.8 Cr).
- A stock that stepped (changepoint 4, a snapshot number with no ₹ of its own): the gap is how far
  the new level sits outside the usual range before the change (its mean ± 2 standard
  deviations), as a share of where it was; inside the usual range, none. ABG: three "TiO2 stock
  stepped down" findings priced at 28–39% of a plant's sales.

Runs made with rising variance 2 or changepoint 3 replay with their rules."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from othor.engine.detectors import common
from othor.engine.sweep import current_versions, run_sweep
from tests.detectors.synth import RUN, context, days, noise, points, spec, weeks

# the open core's Sweep only, whatever plug-in an earlier test in this process loaded
pytestmark = pytest.mark.usefixtures("core_detectors")

D = days(140)
W = weeks(52)


# --- a spread that widened (rising variance 3) ----------------------------------------------


def _spread(x, rev_per_day: float, unit: str = "days", version: str | None = None):
    from othor.engine.detectors.rising_variance import run

    sp = spec(
        lead={
            "name": "Dispatch time",
            "kind": "flow",
            "unit": unit,
            "agg": "avg",
            "breakdowns": ["plant"],
            "at_stake": {"metric": "rev"},
        },
        rev={"name": "Sales", "kind": "flow", "unit": "inr", "agg": "sum", "breakdowns": ["plant"]},
    )
    sp["breakdowns"]["plant"] = {"name": "Plant"}
    pts = points("lead", "day", D, x, "plant", "Nashik")
    pts += points("rev", "day", D, np.full(140, rev_per_day), "plant", "Nashik")
    ctx = context(sp, pts)
    if version is not None:
        ctx.versions = {"rising_variance": version}
    (r,), _ = run(ctx)
    return r, sp, pts


def _linked(r, per_day: float) -> float:
    return per_day * (RUN - dt.date.fromisoformat(r.slots["started"])).days


def test_a_wider_spread_in_days_puts_at_risk_its_extra_spread_as_a_share_of_the_level():
    x = 4.1 + noise(1, 140, 0.4)
    x[-50:] = 4.1 + noise(2, 50, 1.2)  # widens 50 days ago, the level holds
    r, _, _ = _spread(x, 200_000.0)
    assert r.version == "4" and float(r.p_value) < 1e-6
    s = r.slots
    gap = float(s["sd_recent"]) - float(s["sd_prior"])
    share = gap / float(s["mean_prior"])  # about 0.8 days of 4.1: ~20%
    assert 0.1 < share < 0.3
    linked = _linked(r, 200_000.0)
    assert abs(float(r.money) - share * linked) < 1e-4 * linked
    p = r.params
    assert p["at_risk_measure"] == "spread" and p["at_risk_scaling"] == "relative"
    assert p["linked_metric"] == "rev" and abs(float(p["linked_money"]) - linked) < 1
    assert p["at_risk_cap"] == "0.5" and "at_risk_direction" not in p
    used = common.share_text(float(p["at_risk_fraction_used"]))
    assert r.money_basis.startswith(f"{used} of rev")


def test_a_share_whose_spread_doubled_puts_the_extra_points_at_risk():
    """Nashik first-pass QC: about 89.5% every day, its spread from 1 to 3 points."""
    x = 0.895 + noise(3, 140, 0.01)
    x[-50:] = 0.895 + noise(4, 50, 0.03)
    r, _, _ = _spread(x, 1_000_000.0, unit="percent")
    s = r.slots
    gap = float(s["sd_recent"]) - float(s["sd_prior"])  # about 2 points of the whole
    assert 0.01 < gap < 0.03
    assert r.params["at_risk_scaling"] == "share"
    linked = _linked(r, 1_000_000.0)
    assert abs(float(r.money) - gap * linked) < 1e-4 * linked  # ~2% of Nashik's sales, not all


def test_a_huge_widening_is_capped_at_half():
    x = 4.1 + noise(5, 140, 0.2)
    x[-50:] = 4.1 + noise(6, 50, 3.0)
    r, _, _ = _spread(x, 200_000.0)
    assert float(r.params["at_risk_fraction"]) > 0.5  # the extra spread is over half the level
    assert abs(float(r.money) - 0.5 * _linked(r, 200_000.0)) < 1
    assert r.params["at_risk_fraction_used"] == "0.500000"


def test_a_run_made_with_rising_variance_2_keeps_the_whole_linked_money():
    x = 4.1 + noise(1, 140, 0.4)
    x[-50:] = 4.1 + noise(2, 50, 1.2)
    r, _, _ = _spread(x, 200_000.0, version="2")
    assert r.version == "2" and abs(float(r.money) - _linked(r, 200_000.0)) < 1
    assert "linked_money" not in r.params
    assert r.money_basis.startswith("rev for ")


# --- a stock that stepped (changepoint 4) ---------------------------------------------------


def _stock(after: float, version: str | None = None, sd: float = 1_500.0):
    """TiO2 stock at a plant (kg, a snapshot), about 35,000 kg for most of the year, then
    `after` for the last 8 weeks; linked to the plant's sales, ₹1 Cr a week."""
    from othor.engine.detectors.changepoint import run

    stock = {"name": "TiO2 stock", "kind": "snapshot", "unit": "kg", "agg": "sum"}
    stock["at_stake"] = {"metric": "sales"}
    sp = spec(tio2=stock, sales={"name": "Sales", "kind": "flow", "unit": "inr", "agg": "sum"})
    x = 35_000 + noise(31, 52, sd)
    x[-8:] = after + noise(32, 8, sd)
    pts = points("tio2", "week", W, x) + points("sales", "week", W, np.full(52, 1e7))
    ctx = context(sp, pts)
    if version is not None:
        ctx.versions = {"changepoint": version}
    (r,) = [y for y in run(ctx)[0] if y.metric == "tio2"]
    return r, x, sp, pts


def test_a_stock_step_puts_at_risk_only_how_far_it_fell_outside_its_usual_range():
    r, x, _, _ = _stock(21_500.0)
    assert r.version == "10" and r.direction == "down"
    before = x[-34:-8]  # the 26 weeks before the change the test compares
    mean, sd = float(np.mean(before)), float(np.std(before, ddof=1))
    after = float(np.mean(x[-8:]))
    gap = (mean - 2 * sd) - after  # below the low end of the usual range
    linked = 1e7 * 8
    assert abs(float(r.money) - gap / mean * linked) < 1e-4 * linked
    move = (mean - after) / mean
    assert float(r.money) < move * linked  # less than the whole move (v3)
    p = r.params
    assert p["at_risk_measure"] == "outside_usual_range" and p["at_risk_scaling"] == "relative"
    assert abs(float(p["usual_low"]) - (mean - 2 * sd)) < 1e-3
    assert abs(float(p["usual_high"]) - (mean + 2 * sd)) < 1e-3


def test_a_stock_step_inside_its_usual_range_puts_nothing_at_risk():
    r, *_ = _stock(31_000.0, sd=2_500.0)  # a 4,000 kg step, inside mean ± 2 sd
    if r.p_value is not None and float(r.p_value) < 0.01:
        assert float(r.money) == 0


def test_a_run_made_with_changepoint_3_prices_the_whole_move():
    r, x, _, _ = _stock(21_500.0, version="3")
    before, after = float(np.mean(x[-34:-8])), float(np.mean(x[-8:]))
    linked = 1e7 * 8
    assert r.version == "3"
    assert abs(float(r.money) - (before - after) / before * linked) < 1e-4 * linked
    assert "at_risk_measure" not in r.params


def test_a_flow_with_no_rupees_still_prices_its_move():
    """Only a stock reads its usual range; a flow (orders, a share) keeps #138's move."""
    from othor.engine.detectors.changepoint import run

    orders = {"kind": "flow", "unit": "count", "agg": "sum", "at_stake": {"metric": "sales"}}
    sp = spec(orders=orders, sales={"kind": "flow", "unit": "inr", "agg": "sum"})
    x = 1000 + noise(12, 52, 10)
    x[-6:] = 800 + noise(13, 6, 10)
    ctx = context(sp, points("orders", "week", W, x) + points("sales", "week", W, np.full(52, 1e6)))
    (r,) = [y for y in run(ctx)[0] if y.metric == "orders"]
    assert "at_risk_measure" not in r.params and 0.15 < float(r.params["at_risk_fraction"]) < 0.25


# --- one source of truth, versions, the Test tab ---------------------------------------------


def test_new_runs_name_the_new_versions_and_old_ones_replay():
    assert current_versions() == {
        "changepoint": "10",  # 7: 0.44, carry-over; 8: 0.48, #289; 9: 0.49.1, #297; 10: #397
        "rising_variance": "4",  # 4: 0.44, the ×8 always
        "forecast_breach": "2",
        "broken_relationship": "6",  # #168 (0.41); 3: 0.43.1; 4: 0.43.3; 5: 0.43.5; 6: 0.44
        "missing_records": "2",  # a gap ends on the data's newest day (0.42.1)
        "lead_lag": "2",  # week-to-week changes, its own pool (owner, 10 Dec 2026)
        "bimodal_average": "2",  # whole-number ties spread, 82 fixed starts (#426, #427)
        "concentration": "2",  # a period with no total has no share (0.61.9)
        "net_hiding_gross": "2",  # no row in a month is 0 (0.61.12)
        "cross_source": "2",  # a period one source is missing isn't compared (#335)
    }
    _, _, sp, pts = _stock(21_500.0)
    old = {"detector_versions": {"changepoint": "3", "rising_variance": "2"}}
    a = run_sweep(sp, "h", RUN, [], pts, {}, dict(old))
    b = run_sweep(sp, "h", RUN, [], pts, {}, dict(old))
    new = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": current_versions()})
    assert a.doc["results_hash"] == b.doc["results_hash"] != new.doc["results_hash"]


def test_the_test_tab_says_how_the_gap_was_read():
    from othor.web.sweep_view import at_risk_setting

    x = 4.1 + noise(1, 140, 0.4)
    x[-50:] = 4.1 + noise(2, 50, 1.2)
    r, sp, _ = _spread(x, 200_000.0)
    name, text = at_risk_setting(r.params, sp) or ("", "")
    assert name == "Money at risk" and "of Sales (₹" in text
    assert "the extra spread as a share of the usual level" in text
    s, *_ = _stock(21_500.0)
    _, text = at_risk_setting(s.params, {"metrics": {"sales": {"name": "Sales"}}}) or ("", "")
    assert "how far it went outside its usual range, as a share of where it was" in text
