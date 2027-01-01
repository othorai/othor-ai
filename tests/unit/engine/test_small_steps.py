# SPDX-License-Identifier: Apache-2.0
"""#539 (owner, 29 Dec 2026): a step under half a day (or half an hour) in a duration puts none of
its linked ₹ at risk, however large a share of a tiny level it is (0.17 → 0.33 days to get paid was
sized at half of the collections). A run made with changepoint 10 replays as made."""

from __future__ import annotations

import numpy as np
import pytest

from othor.engine.detectors import common
from othor.engine.sweep import run_sweep
from othor.web.smaller_view import kind_of
from tests.detectors.synth import RUN, noise, points, spec, weeks

pytestmark = pytest.mark.usefixtures("core_detectors")

W = weeks(52)


def _night(before: float, after: float, unit: str = "days", version: str = "11"):
    pay = {"kind": "flow", "unit": unit, "agg": "avg", "at_stake": {"metric": "sales"}}
    sp = spec(pay=pay, sales={"kind": "flow", "unit": "inr", "agg": "sum"})
    x = before + noise(5, 52, 0.01)
    x[-8:] += after - before
    pts = points("pay", "week", W, x) + points("sales", "week", W, np.full(52, 6e7))
    out = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": {"changepoint": version}})
    (r,) = [y for y in out.results if y["detector"] == "changepoint" and y["metric"] == "pay"]
    return r, sp


@pytest.mark.parametrize(
    ("unit", "before", "after", "want"),
    [
        ("days", 0.17, 0.33, "0.5"),
        ("days", 0.33, 0.17, "0.5"),  # either way
        ("days", 1.0, 1.5, None),  # half a day is enough
        ("days", 0.745, 1.789, None),  # Surat's dispatch spread
        ("hours", 2.0, 2.4, "0.5"),
        ("hours", 2.5, 6.0, None),  # a support desk's first reply
        ("count", 0.2, 0.3, None),  # only durations have a least step
        ("percent", 0.01, 0.02, None),
    ],
)
def test_the_least_step_per_unit(unit, before, after, want):
    assert common.too_small(unit, before, after) == want


def test_a_step_of_hours_on_a_tiny_level_has_no_money():
    r, sp = _night(0.17, 0.33)
    assert float(r["p_value"]) < 0.01  # a real step, too small to matter
    assert r["money"] is None and r["reason"] == "below materiality"
    assert r["params"]["at_risk_too_small"] == "0.5"
    assert kind_of(r, sp) is None  # never "no money linked": its money is linked


@pytest.mark.parametrize("version", ["10", "11"])
def test_a_step_of_a_day_keeps_its_money(version):
    r, _ = _night(1.0, 2.0, version=version)
    assert float(r["money"]) > 0 and "at_risk_too_small" not in r["params"]


def test_a_run_made_with_version_10_replays_as_made():
    r, _ = _night(0.17, 0.33, version="10")
    assert r["version"] == "10" and abs(float(r["money"]) - 0.5 * 8 * 6e7) < 1
    assert "at_risk_too_small" not in r["params"]


# --- a spread's step is sized as rising variance sizes it ------------------------------------


def _spread_night(before: float, after: float, version: str = "11", level: float = 4.0):
    time = {"kind": "flow", "unit": "days", "agg": "avg", "at_stake": {"metric": "sales"}}
    wide = {**time, "agg": "stddev", "family": "time", "variant": "spread"}
    sp = spec(time=time, wide=wide, sales={"kind": "flow", "unit": "inr", "agg": "sum"})
    x = before + noise(5, 52, 0.02)
    x[-8:] += after - before
    pts = points("wide", "week", W, x) + points("sales", "week", W, np.full(52, 6e7))
    pts += points("time", "week", W, np.full(52, level))
    out = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": {"changepoint": version}})
    (r,) = [y for y in out.results if y["detector"] == "changepoint" and y["metric"] == "wide"]
    return r


def test_a_spread_step_is_read_against_the_level_not_the_old_spread():
    r = _spread_night(1.2, 2.4)  # doubled: +1.2 days on dispatch times of 4 days: 30%
    assert abs(float(r["money"]) - 0.30 * 8 * 6e7) < 0.01 * 8 * 6e7
    assert r["params"]["at_risk_measure"] == "spread"
    assert float(r["params"]["spread_level"]) == 4.0
    assert float(r["slots"]["before"]) < 1.3  # the words keep the spread's own values


def test_version_10_sizes_a_doubled_spread_at_the_cap():
    r = _spread_night(1.2, 2.4, version="10")
    assert abs(float(r["money"]) - 0.5 * 8 * 6e7) < 0.01 * 8 * 6e7


def test_a_spread_that_narrows_puts_nothing_at_risk():
    r = _spread_night(2.4, 1.2)
    assert float(r["money"]) == 0 and r["reason"] == "below materiality"
