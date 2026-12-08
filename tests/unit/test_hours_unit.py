# SPDX-License-Identifier: Apache-2.0
"""#146 (25 Nov 2026): a number in hours (Dispatch time, 5.4 h) printed without a unit. Hours is a
duration unit beside days: the same short form on tiles and charts ('5.4 h'), 'hours' in Sweep's
sentences, read back from a typed '6 h' or '6 hours'."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.briefs import values
from othor.charts.spec import Unit
from othor.core import fmt

M = {"unit": "hours", "name": "Dispatch time"}


def test_a_metric_may_be_in_hours() -> None:
    from typing import get_args

    from othor.ontology.types import Unit as MetricUnit

    assert "hours" in get_args(MetricUnit)


def test_fmt_hours() -> None:
    assert fmt.hours(Decimal("5.4")) == "5.4 h"
    assert fmt.hours(6, decimals=0) == "6 h"


@pytest.mark.parametrize(("v", "want"), [("5.4", "5.4 h"), ("6", "6 h"), ("5.46", "5.5 h")])
def test_values_text(v: str, want: str) -> None:
    assert values.text("hours", Decimal(v)) == want


@pytest.mark.parametrize("typed", ["6", "6 h", "6h", "6 hours", "6 hrs", "6 hr"])
def test_values_parse(typed: str) -> None:
    assert values.parse("hours", typed) == Decimal(6)


def test_goal_figures_and_bands() -> None:
    assert values.goal_target("hours", Decimal("4.5")) == "4.5 h"
    assert values.goal_value("hours", Decimal("4.53"), like=Decimal("4.5")) == "4.5 h"
    assert values.band("hours", Decimal("4"), Decimal("6")) == "4–6 h"
    assert values.band("hours", Decimal("4.2"), Decimal("6.1"), like=Decimal("5.5")) == "4.2–6.1 h"


def test_chart_unit_and_axis_label() -> None:
    from othor.charts.svg import _value

    u = values.chart_unit("hours")
    assert u == Unit("hours", decimals=1)
    assert _value(5.4, u) == "5.4 h"


def test_sweep_sentence_says_hours() -> None:
    from othor.engine import sweep_text

    assert sweep_text._unit({"slots": {"unit": "hours"}}, Decimal("5.4")) == "5.4 hours"


def test_finding_chart_unit() -> None:
    from othor.engine import finding_charts

    spec = {"metrics": {"dispatch_time": M}}
    u = finding_charts._unit(spec, "dispatch_time")
    assert u.type == "hours"
    assert finding_charts._label(u, 5.4) == "5.4 h"


def test_good_when_range_in_hours() -> None:
    from othor.ontology import good_direction

    assert good_direction.range_text(M, Decimal("4"), Decimal("6")) == "4–6 hours"
    assert good_direction.UNIT_WORD["hours"] == "hours"


def test_a_duration_is_not_added_up() -> None:
    from othor.engine.detectors.rising_variance import INTENSIVE_UNITS

    assert "hours" in INTENSIVE_UNITS


def test_pages_show_hours() -> None:
    from othor.web import setup_view, sweep_view

    assert setup_view.value_text(Decimal("5.4"), "hours") == "5.4 h"
    assert sweep_view._unit_value(Decimal("5.4"), "hours") == "5.4 hours"
    assert sweep_view._watch_unit("hours", [5.4])[0].type == "hours"
