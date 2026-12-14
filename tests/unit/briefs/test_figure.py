# SPDX-License-Identifier: Apache-2.0
"""0.48 "One figure, one place" (owner, 4 Dec 2026): every metric figure goes through one
unit-aware formatter, `values.figure`, and every goal is said one way, "at today’s pace
{projection} against the {target} goal". Each unit × kind, and the places that wrote a figure
their own way before (a ratio's watch, chart and setup value; a share's change; a goal in days)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.briefs import values
from othor.briefs.values import figure, figure_style
from othor.core import fmt


@pytest.fixture(autouse=True)
def _inr():
    with fmt.money_style("INR"), figure_style(None):
        yield


D = Decimal

LEVEL = [
    ("inr", "46200000", "₹4.62 Cr"),
    ("inr", "980000", "₹9.8 L"),
    ("inr", "3.62", "₹3.62"),
    ("days", "45", "45 d"),
    ("hours", "5.4", "5.4 h"),
    ("percent", "0.38", "38%"),
    ("ratio", "0.95", "95%"),
    ("ratio", "2.9", "2.9×"),  # a multiple, never 290% (#173)
    ("metres", "175436", "1,75,436 m"),
    ("count", "1234", "1,234"),
    (None, "12.5", "12.5"),
]


@pytest.mark.parametrize(("unit", "v", "want"), LEVEL)
def test_a_level_in_its_unit(unit, v, want):
    assert figure(unit, D(v)) == want


@pytest.mark.parametrize(
    ("unit", "v", "want"),
    [
        ("inr", "-14000000", "−₹1.4 Cr"),
        ("inr", "450000", "+₹4.5 L"),
        ("days", "2.3", "+2.3 d"),  # a part of a day kept (#265)
        ("days", "-0.3", "−0.3 d"),  # never "+0 d"
        ("percent", "0.02", "+2 points"),  # a share moves in points
        ("percent", "-0.015", "−1.5 points"),
        ("percent", "0.01", "+1 point"),
        ("count", "-12", "−12"),
        ("metres", "1200", "+1,200 m"),
    ],
)
def test_a_change_in_its_unit(unit, v, want):
    assert figure(unit, D(v), "change") == want


def test_a_ratio_changes_in_points_as_a_share_and_as_a_multiple_above_one():
    assert figure("ratio", D("0.02"), "change", among=(D("0.40"), D("0.42"))) == "+2 points"
    assert figure("ratio", D("0.3"), "change", among=(D("2.9"), D("3.2"))) == "+0.3×"


def test_a_relative_change_and_a_share_in_points():
    assert figure("inr", D("0.05"), "relative") == "+5%"
    # 40% → 42%: '+2 points', never '+5%' (a percent of itself)
    assert figure("percent", D("0.05"), "relative", among=(D("0.40"), D("0.42"))) == "+2 points"


def test_fine_said_card_band():
    assert figure("percent", D("0.384"), "fine") == "38.4%"
    assert figure("ratio", D("2.934"), "fine") == "2.93×"
    assert figure("days", D("45.31"), "fine") == "45.3 d"
    assert figure("days", D("45.31"), "said") == "45.3 days"
    assert figure("ratio", D("2.9"), "said") == "2.9×"
    assert figure("percent", D("0.032"), "card") == "3.2%"
    assert figure("ratio", D("2.9"), "card") == "2.9×"
    assert figure("days", D("4.3"), "card") == "4.3 d"
    assert figure("inr", D("5590000"), "band", hi=D("5850000")) == "₹55.9–58.5 L"
    assert figure("days", D("38"), "band", hi=D("44"), like=D("45")) == "38–44 d"
    with pytest.raises(ValueError):
        figure("inr", 1, "nonsense")


@pytest.mark.parametrize(
    ("unit", "proj", "target", "want"),
    [
        ("inr", "572000000", "600000000", "at today’s pace ₹57.2 Cr against the ₹60 Cr goal"),
        ("days", "44", "45", "at today’s pace 44 d against the 45 d goal"),
        ("days", "3.62", "3.5", "at today’s pace 3.6 d against the 3.5 d goal"),
        ("inr_per_metre", "3.236", "3.10", "at today’s pace ₹3.24 against the ₹3.10 goal"),
        ("count", "209772.8", "227200", "at today’s pace 2,09,773 against the 2,27,200 goal"),
        ("percent", "0.955", "0.96", "at today’s pace 95.5% against the 96% goal"),
        ("ratio", "2.9", "3", "at today’s pace 2.9× against the 3.0× goal"),
        ("metres", "175436", "180000", "at today’s pace 1,75,436 m against the 1,80,000 m goal"),
    ],
)
def test_the_one_goal_wording(unit, proj, target, want):
    assert values.goal_words(unit, D(proj), D(target)) == want


def test_a_goal_in_days_is_never_money():
    assert "₹" not in values.goal_words("days", D("47"), D("45"))
    assert "₹" not in figure("days", D("47"), "goal", like=D("45"))


def test_a_watched_indicator_in_its_unit():
    ind = values.indicator_text
    assert ind(D("0.5"), "value", "count") == "0.5"  # a count is never '50%'
    assert ind(D("2.9"), "value", "ratio") == "2.9×"
    assert ind(D("0.95"), "value", "ratio") == "95%"
    assert ind(D("0.45"), "value", "percent") == "45%"  # a level, never '+45%'
    assert ind(D("0.10"), "vs_average", "percent") == "+10%"
    assert ind(D("29"), "value", "days") == "29 days"
    assert ind(D("6400000"), "value", "inr") == "₹64 L"
    assert ind(D("0.13"), "value", None) == "13%"  # a number the spec doesn't name: as before
    with figure_style("8"):  # a run sealed before writes as it did (rule 2)
        assert ind(D("2.9"), "value", "ratio") == "2.9"


def test_whats_ahead_uses_the_company_big_unit_from_style_9():
    with fmt.money_style("USD"):
        assert values.ahead_value("inr", D("5000000")) == "$5M"
        # figure style 11 (#316): each end to three figures, no '.0'
        assert values.ahead_band("inr", D("4000000"), D("6000000")) == "$4–6M"
        with figure_style("10"):
            assert values.ahead_band("inr", D("4000000"), D("6000000")) == "$4.0–6.0M"
        with figure_style("8"):  # sealed before: under a crore, as `text` wrote it
            assert values.ahead_band("inr", D("4000000"), D("6000000")) == "$4M–6M"


# --- the places that wrote a figure their own way ------------------------------------------------


def test_the_watch_form_writes_a_ratio_and_a_percent_level_in_their_unit():
    from othor.web import sweep_view as sv

    assert sv._unit_value(D("2.9"), "ratio") == "2.9×"
    assert sv._unit_value(D("0.95"), "ratio") == "95%"  # never '1'
    assert sv._unit_value(D("0.45"), "percent") == "45%"  # a level, never '+45%'
    assert sv._unit_value(D("0.10"), "percent", "vs_average") == "+10%"
    for v, unit, kind in [
        ("2.9", "ratio", "value"),
        ("0.95", "ratio", "value"),
        ("0.45", "percent", "value"),
        ("0.10", "percent", "vs_average"),
        ("29", "days", "value"),
        ("5.4", "hours", "value"),
        ("6400000", "inr", "value"),
    ]:
        shown = sv.threshold_text(v, unit, kind)
        assert D(sv.parse_threshold(shown, unit)) == D(v), (shown, unit)


def test_an_evidence_count_is_never_money():
    from othor.web import sweep_view as sv

    assert sv._cell("120000", "value", "count") == "1,20,000"
    assert sv._cell("120000", "value", "inr") == "₹1.2 L"
    assert sv._cell("120000", "value") == "₹1.2 L"  # no unit named: as before
    assert sv._cell("0.012", "share") == "1.2%"


def test_setup_writes_a_ratio_as_a_multiple():
    from othor.web.setup_view import value_text

    assert value_text(D("2.9"), "ratio") == "2.9×"  # never '2.90'
    assert value_text(D("0.384"), "percent") == "38.4%"


def test_a_chart_writes_a_multiple():
    from othor.charts.spec import Unit
    from othor.charts.svg import _value
    from othor.engine.finding_charts import _label

    assert _value(2.9, Unit("times", decimals=1)) == "2.9×"
    assert _label(Unit("times", decimals=1), 2.9) == "2.9×"
    # "ratio" is a plain number on a chart: an index, how closely two move, a rate
    assert _value(100, Unit("ratio", decimals=0)) == "100"
    assert _value(0.21, Unit("ratio", decimals=2)) == "0.21"
    with figure_style("8"):  # a chart sealed before drew a multiple as "ratio" and keeps it
        assert _label(Unit("ratio", decimals=1), 2.9) == "2.9"
        from othor.engine.finding_charts import _scaled

        assert _scaled({"metrics": {"r": {"unit": "ratio"}}}, "r", [2.9])[0].type == "ratio"


def test_a_chart_label_says_money_in_the_chart_unit():
    from othor.charts.spec import Unit
    from othor.charts.svg import _said

    assert _said(42.7, Unit("currency", "INR", "l", 1)) == "₹42.7 L"
    assert _said(-4.46, Unit("currency", "INR", "cr", 2)) == "−₹4.46 Cr"
    assert _said(7.06, Unit("currency", "INR", "none", 2)) == "₹7.06"


def test_chat_cards_say_a_share_change_in_points():
    from othor.tools import answers

    assert answers.signed("percent", D("0.05")) == "+5 points"
    assert answers.moved("percent", D("-0.05")) == "down 5 points"
    assert answers.signed("inr", D("12100000")) == "+₹1.21 Cr"
    assert answers.signed("days", D("0.3")) == "+0.3 d"


def test_a_goal_breach_in_days_says_days_and_the_one_wording():
    from othor.engine import sweep_text

    spec = {"metrics": {"dso": {"name": "DSO", "unit": "days"}}}
    f = {
        "detector": "forecast_breach",
        "metric": "dso",
        "direction": "up",
        "slots": {
            "kind": "goal",
            "target": "45",
            "projection": "47",
            "short_by": "-2",
            "by": "2027-03-31",
            "direction": "at_most",
        },
    }
    w = sweep_text.words(f, spec)
    assert w["title"] == "DSO: at today’s pace 47 d against the 45 d goal"
    assert "₹" not in " ".join(str(v) for v in w.values())
    with figure_style("8"):  # a run sealed before replays its own words (rule 2)
        assert sweep_text.words(f, spec)["title"] == "DSO is tracking ₹47 against the ₹45 goal"
