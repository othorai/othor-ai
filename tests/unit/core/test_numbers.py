# SPDX-License-Identifier: Apache-2.0
"""Typed numbers (0.52): a value carries its amount and its kind; `N.show` prints one value and
`N.group` prints a group (a value with its range, a "from → to", a chart axis) in one scale and one
number of decimals, all-zero decimals dropped by one rule. The kind comes once from the Business
Model number; the currency (and with it the Indian or western grouping) from the company setting."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.core import fmt
from othor.core.numbers import N, Value


@pytest.fixture
def usd():
    with fmt.money_style("USD"):
        yield


# --- the value ---------------------------------------------------------------------------------


def test_a_value_carries_its_amount_and_kind():
    v = N.money(Decimal("9910000"))
    assert v.kind == "money" and v.amount == Decimal("9910000") and v.currency == "INR"
    assert N.percent(0.97).amount == Decimal("0.97")
    assert N.rate(52.9, per="metre").per == "metre"
    with pytest.raises(ValueError):
        Value(Decimal(1), "furlongs")


def test_the_currency_comes_from_the_company_setting(usd):
    assert N.money(5).currency == "USD"


def test_the_kind_comes_from_the_business_model_number():
    assert N.of("inr", 1).kind == "money"
    assert N.of("inr_per_metre", 1).kind == "rate"
    assert N.of("inr_per_metre", 1).per == "metre"
    assert N.of("percent", 0.5).kind == "percent"
    assert N.of("ratio", 0.5).kind == "ratio"
    assert N.of("days", 4).kind == "days"
    assert N.of("hours", 4).kind == "hours"
    assert N.of("metres", 4).kind == "quantity"
    assert N.of("count", 4).kind == "count"
    assert N.of(None, 4).kind == "number"
    spec = {"metrics": {"dso": {"unit": "days"}, "net_revenue": {"unit": "inr"}}}
    assert N.of_metric(spec, "dso", 44).kind == "days"
    assert N.of_metric(spec, "net_revenue", 1).kind == "money"
    assert N.of_metric(spec, "unknown", 1).kind == "number"


def test_show_refuses_a_bare_number():
    with pytest.raises(TypeError):
        N.show(3.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        N.group([N.money(1), 2.0])  # type: ignore[list-item]


# --- one value ---------------------------------------------------------------------------------


def test_show_one_value_by_its_kind():
    assert N.show(N.money(46200000)) == "₹4.62 Cr"
    assert N.show(N.money(9910000)) == "₹99.1 L"
    assert N.show(N.money(3.62)) == "₹3.62"
    assert N.show(N.money(-1400000), sign=True) == "−₹14 L"
    assert N.show(N.count(40904.4)) == "40,904"
    assert N.show(N.percent(0.38)) == "38%"
    assert N.show(N.percent(0.384), decimals=1) == "38.4%"
    assert N.show(N.points(0.02)) == "+2 points"
    assert N.show(N.points(-0.01)) == "−1 point"
    assert N.show(N.ratio(0.95)) == "95%"
    assert N.show(N.ratio(2.895)) == "2.9×"
    assert N.show(N.multiple(2.895)) == "2.9×"
    assert N.show(N.days(45)) == "45 d"
    assert N.show(N.hours(5.4)) == "5.4 h"
    assert N.show(N.quantity(175436, "m")) == "1,75,436 m"
    assert N.show(N.rate(52.94, per="metre")) == "₹52.9"
    assert N.show(N.number(1.25), decimals=2) == "1.25"


def test_show_keeps_the_old_function_outputs_exactly():
    """The call sites moved behind `show` print what they printed (mechanical move, rule 2)."""
    for x in (0, 1, -1, 3.5, 40904.45, 12345678, Decimal("0.049")):
        assert N.show(N.count(x)) == fmt.num(x)
        assert N.show(N.count(x), decimals=1, sign=True) == fmt.num(x, decimals=1, sign=True)
        assert N.show(N.percent(x)) == fmt.pct(x)
        assert N.show(N.percent(x), decimals=1, sign=True) == fmt.pct(x, decimals=1, sign=True)
        assert N.show(N.money(x)) == fmt.money(x)
        assert N.show(N.money(x), sign=True) == fmt.money(x, sign=True)
        assert N.show(N.money(x), scale="auto") == fmt.inr(x)
        assert N.show(N.money(x), scale="l", decimals=2) == fmt.inr(x, unit="l", decimals=2)
        assert N.show(N.money(x), scale="as_is") == fmt.inr_plain(x)
        assert N.show(N.money(x), scale="as_is", decimals=2) == fmt.inr_plain(x, decimals=2)
        assert N.show(N.multiple(x)) == fmt.times(x)
        assert N.show(N.days(x), decimals=1) == fmt.days(x)
        assert N.show(N.hours(x), decimals=1) == fmt.hours(x)
        assert N.show(N.duration(x, "ms")) == fmt.ms(x)
        assert N.show(N.duration(x, "s"), decimals=1) == fmt.seconds(x)
        assert N.show(N.count(x), short=True) == fmt.count_short(x)


def test_usd_and_its_western_grouping(usd):
    assert N.show(N.money(1_250_000)) == "$1.25M"
    assert N.show(N.count(1234567)) == "1,234,567"
    assert N.show(N.quantity(175436, "m")) == "175,436 m"


# --- a group: one scale, one number of decimals -----------------------------------------------


def test_a_value_and_its_range_share_one_money_scale():
    """#316: '₹99.1 L expected' beside '₹0.86 Cr – ₹1.12 Cr'."""
    v, lo, hi = N.money(9910000), N.money(8600000), N.money(11200000)
    assert N.group([v, lo, hi]) == ["₹0.99 Cr", "₹0.86 Cr", "₹1.12 Cr"]
    assert N.show_range(v, lo, hi) == ("₹0.99 Cr", "₹0.86–1.12 Cr")


def test_a_group_under_a_crore_stays_in_lakh():
    assert N.show_range(N.money(5470000), N.money(4510000), N.money(6430000)) == (
        "₹54.7 L",
        "₹45.1–64.3 L",
    )


def test_a_group_of_parts_and_their_total():
    """#317 d: the parts of a move and its total read in one scale: −₹0.19 Cr, never −₹19 L."""
    net, fall, rise = N.money(-1900000), N.money(-14000000), N.money(12100000)
    assert N.group([net, fall, rise], sign=True) == ["−₹0.19 Cr", "−₹1.40 Cr", "+₹1.21 Cr"]


def test_a_group_drops_all_zero_decimals_by_one_rule():
    """#294: '8.4% to 14.0%' and '100.0% to 100.0%'."""
    assert N.group([N.percent(0.084), N.percent(0.14)], decimals=1) == ["8.4%", "14%"]
    assert N.group([N.money(10_000_000), N.money(11_000_000)]) == ["₹1 Cr", "₹1.1 Cr"]
    assert N.group([N.money(10_000_000), N.money(11_200_000)]) == ["₹1 Cr", "₹1.12 Cr"]
    # a place that is zero in every member is dropped from the whole group
    assert N.show_range(N.money(640_000), N.money(580_000), N.money(710_000)) == (
        "₹6.4 L",
        "₹5.8–7.1 L",
    )
    assert N.show_range(N.percent(1), N.percent(1), N.percent(1)) == ("100%", "100%")


def test_a_rate_as_a_percent_never_a_decimal():
    """#131: '1.0 expected · 0.9 to 1.0' for 97%."""
    assert N.show_range(N.ratio(0.97), N.ratio(0.94), N.ratio(0.99)) == ("97%", "94–99%")
    assert N.show_range(N.of("ratio", 2.9), N.of("ratio", 2.2), N.of("ratio", 3.6)) == (
        "2.9×",
        "2.2–3.6×",
    )


def test_two_figures_that_differ_never_read_alike():
    assert N.group([N.percent(0.081), N.percent(0.084)]) == ["8.1%", "8.4%"]
    assert N.group([N.days(4.1), N.days(4.14)]) == ["4.10 d", "4.14 d"]
    assert N.group([N.days(37), N.days(50)]) == ["37 d", "50 d"]


def test_an_axis_is_a_group():
    """An axis's ticks share their decimals ('₹4.5 Cr', '₹5.5 Cr'; '10%', '15%', #294)."""

    def axis(vs):
        return N.group(vs, exact=True)

    assert axis([N.money(45_000_000), N.money(55_000_000)]) == ["₹4.5 Cr", "₹5.5 Cr"]
    assert axis([N.percent(0.10), N.percent(0.15)]) == ["10%", "15%"]
    assert axis([N.percent(0.125), N.percent(0.15)]) == ["12.5%", "15%"]
    assert axis([N.count(50000), N.count(100000)]) == ["50,000", "1,00,000"]
    assert axis([N.quantity(50000, "m"), N.quantity(100000, "m")]) == [
        "50,000 m",
        "1,00,000 m",
    ]


def test_a_group_can_take_its_charts_scale():
    assert N.group([N.money(7_640_000), N.money(9_420_000)], scale="cr") == [
        "₹0.76 Cr",
        "₹0.94 Cr",
    ]


def test_a_groups_money_scale_is_the_one_its_members_are_printed_in():
    """0.52 (owner, 7 Dec): a breach's words set the scale its chart is drawn in, so the scale a
    group prints in can be asked for and handed to a chart."""
    lakh = [N.money(9_420_000), N.money(5_470_000), N.money(4_510_000), N.money(6_430_000)]
    assert N.money_scale(lakh) == "l"
    assert N.group(lakh, scale=N.money_scale(lakh)) == N.group(lakh)
    assert N.money_scale([N.money(9_996_000)]) == "cr"  # rounding reaches the next unit
    assert N.money_scale([N.money(12_000_000), None]) == "cr"
    assert N.money_scale([N.money(56_000)]) == "plain"
    with fmt.money_style("USD"):
        assert N.money_scale([N.money(941_000)]) == "k"
        assert N.money_scale([N.money(5_410_000)]) == "m"
        assert N.money_scale([N.money(941)]) == "plain"


def test_a_group_reaching_a_crore_prints_in_crore():
    """Owner, 7 Dec 2026: lakh only while every figure is under ₹1 Cr; one figure at ₹1 Cr and
    the whole group is in crore (never '₹102 L'); the same for $M and $K."""
    lakh = [N.money(9_420_000), N.money(5_470_000)]
    assert N.group(lakh) == ["₹94.2 L", "₹54.7 L"]
    assert N.group([*lakh, N.money(10_200_000)]) == ["₹0.94 Cr", "₹0.55 Cr", "₹1.02 Cr"]
    assert N.money_scale([*lakh, N.money(10_000_000)]) == "cr"
    with fmt.money_style("USD"):
        assert N.group([N.money(941_000), N.money(1_020_000)]) == ["$0.94M", "$1.02M"]
        assert N.money_scale([N.money(941_000), N.money(999_000)]) == "k"


def test_a_usd_group(usd):
    assert N.show_range(N.money(991_000), N.money(860_000), N.money(1_120_000)) == (
        "$0.99M",
        "$0.86–1.12M",
    )
    assert N.group([N.money(45_800), N.money(59_400)]) == ["$45.8K", "$59.4K"]


def test_a_group_holds_one_kind():
    with pytest.raises(TypeError):
        N.group([N.money(1), N.percent(0.1)])


def test_a_group_with_missing_members():
    assert N.group([N.money(5_470_000), None, N.money(6_430_000)]) == ["₹54.7 L", "", "₹64.3 L"]
    assert N.group([]) == []


def test_a_small_member_never_reads_as_zero():
    out = N.group([N.money(11_200_000), N.money(5_000)])
    assert out[0] == "₹1.12 Cr" and out[1] == "<₹0.01 Cr"
    assert N.group([N.money(11_200_000), N.money(0)]) == ["₹1.12 Cr", "₹0"]


def test_a_range_with_a_negative_end():
    assert N.show_range(N.money(1_000_000), N.money(-2_000_000), N.money(4_000_000)) == (
        "₹10 L",
        "−₹20 L to ₹40 L",
    )
    assert N.show_range(N.money(-1_000_000), N.money(-4_000_000), N.money(-2_000_000))[1] == (
        "−₹40 L to −₹20 L"
    )


def test_a_value_prints_itself_in_an_f_string():
    assert f"{N.count(1234)} tests" == "1,234 tests"
    assert f"{N.percent(0.123):+.1}" == N.show(N.percent(0.123), sign=True, decimals=1) == "+12.3%"
    assert f"{N.number(1.234):.2}" == "1.23"
    with pytest.raises(ValueError):
        f"{N.count(1):>10}"
