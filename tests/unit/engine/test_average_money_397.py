# SPDX-License-Identifier: Apache-2.0
"""#397 (14 Dec 2026): a step in an average is never multiplied into money. Average order value
went from $14.5K to $18.1K an order and the brief said "Up $39K": the $3.6K step × 11 weeks held,
as if each week were money flowing. An average (money divided by a count: order value ÷ orders)
moves by its step, as a stock does; a flow keeps step × weeks. Changepoint 10; a run made with 9
or before replays as made."""

from __future__ import annotations

import pytest

from othor.engine.detectors import common
from tests.detectors.synth import context, noise, points, spec, weeks

pytestmark = pytest.mark.usefixtures("core_detectors")

W = weeks(52)


def _world(**cp: str):
    aov = {
        "name": "Average order value",
        "kind": "flow",
        "unit": "inr",
        "type": "derived",
        "components": ["orders_value", "orders"],
    }
    sp = spec(
        aov=aov,
        orders_value={"name": "Order value", "kind": "flow", "unit": "inr"},
        orders={"name": "Orders", "kind": "flow", "unit": "count"},
    )
    x = 14_500 + noise(31, 52, 150)
    x[-11:] += 3_600  # a step up of $3.6K an order, 11 weeks ago
    ctx = context(sp, points("aov", "week", W, x))
    ctx.versions = {**ctx.versions, **cp}
    return ctx


def _aov(ctx):
    from othor.engine.detectors.changepoint import run

    (r,) = [y for y in run(ctx)[0] if y.metric == "aov"]
    return r


def test_an_average_is_money_divided_by_a_count():
    ctx = _world()
    assert common.is_average(ctx, "aov")
    assert not common.is_average(ctx, "orders_value") and not common.is_average(ctx, "orders")


def test_a_step_in_an_average_is_its_step_not_step_times_weeks():
    r = _aov(_world())
    assert r.version == "10"
    step = float(r.params["moved_money"]) if "moved_money" in r.params else float(r.money)
    assert 3_300 < step < 3_900  # the $3.6K step, not 11 × it
    assert "×" not in (r.money_basis or "") and r.money_basis.startswith("step in aov from")


def test_a_run_made_with_changepoint_9_replays_as_made():
    r = _aov(_world(changepoint="9"))
    assert r.version == "9"
    step = float(r.params["moved_money"]) if "moved_money" in r.params else float(r.money)
    assert step > 30_000 and "× 11 weeks" in r.money_basis
