# SPDX-License-Identifier: Apache-2.0
"""Figure style 19 (owner, 14 Dec 2026, option B of ~/Desktop/othor-preview/parts-chart-1214): a
finding where one part hid another draws exactly those two parts in colour, every other part folded
into one grey bar named by the breakdown ("6 other channels"), then the total: four bars for any
number of parts. A finding that names no pair (option C) draws the three largest moves, then
"N others", then the total. A run sealed before style 19 keeps its bar per part."""

from __future__ import annotations

from decimal import Decimal

from othor.briefs import values as vals
from othor.engine import finding_charts

CONTRIB = {
    "Grocery chain": "-1250000",
    "Warehouse club": "876000",
    "Independent grocer": "-134000",
    "Web store": "-47300",
    "Mass and drug": "-19500",
    "Convenience distributor": "-12100",
    "Corporate dining": "6470",
    "Foodservice distributor": "53800",
}
NET = str(sum(Decimal(v) for v in CONTRIB.values()))
SPEC = {"metrics": {"net_revenue": {"name": "Net revenue"}}, "detectors": {}}


def _f(pair: bool = True) -> dict:
    sl = {
        "net": NET,
        "previous": "2026-10-01",
        "period": "2026-11-01",
        "contributions": CONTRIB,
    }
    if pair:
        sl["fall"] = {"name": "Grocery chain", "change": "-1250000", "z": "-3"}
        sl["rise"] = {"name": "Warehouse club", "change": "876000", "z": "3"}
    return {
        "fingerprint": "abc",
        "detector": "net_hiding_gross",
        "metric": "net_revenue",
        "family_breakdown": "channel",
        "slots": sl,
    }


def _bars(spec):
    return [(c.key, c.role, round(c.value * 1_000_000)) for c in spec.categories]


def test_a_pair_draws_its_two_parts_the_rest_folded_and_the_total() -> None:
    spec = finding_charts._nhg(_f(), None, SPEC)
    keys = [c.key for c in spec.categories]
    assert keys == ["Grocery chain", "Warehouse club", "6 other channels", "Total"]
    roles = [c.role for c in spec.categories]
    assert roles == ["negative", "positive", "muted", "neutral"]
    other = Decimal(NET) - Decimal("-1250000") - Decimal("876000")
    assert spec.categories[2].label.startswith("−")  # the folded parts fell, net
    total = sum(Decimal(str(c.value)) for c in spec.categories[:3])
    assert abs(total - Decimal(str(spec.categories[3].value))) < Decimal("0.02")
    assert other < 0


def test_no_pair_draws_the_three_largest_then_others() -> None:
    spec = finding_charts._nhg(_f(pair=False), None, SPEC)
    keys = [c.key for c in spec.categories]
    assert keys == [
        "Grocery chain",
        "Warehouse club",
        "Independent grocer",
        "5 others",
        "Total",
    ]
    assert spec.categories[3].role == "muted"


def test_one_other_part_is_named_in_the_singular() -> None:
    f = _f()
    f["slots"]["contributions"] = {k: CONTRIB[k] for k in list(CONTRIB)[:3]}
    f["slots"]["net"] = str(sum(Decimal(v) for v in f["slots"]["contributions"].values()))
    spec = finding_charts._nhg(f, None, SPEC)
    assert [c.key for c in spec.categories][2] == "1 other channel"


def test_a_run_sealed_before_style_19_keeps_a_bar_per_part() -> None:
    with vals.figure_style("18"):
        spec = finding_charts._nhg(_f(), None, SPEC)
    keys = [c.key for c in spec.categories]
    assert "6 other channels" not in keys and keys[-1] == "Total"
    assert "Grocery chain" in keys and "Warehouse club" in keys


def test_a_breakdown_without_words_is_named_by_its_own_name_and_a_nil_rest_reads_zero() -> None:
    """Indigo's region has no entity words: the folded bar is "3 other regions" and the title
    "by region"; a rest that is nothing at the chart's scale (₹2.76 beside crores) reads ₹0."""
    contrib = {"South": "-14000000", "West": "12100000", "North": "1000", "East": "-1276"}
    contrib["Central"] = "-2.76"
    sl = {
        "net": str(sum(Decimal(v) for v in contrib.values())),
        "previous": "2026-09-01",
        "period": "2026-10-01",
        "contributions": contrib,
        "fall": {"name": "South", "change": "-14000000", "z": "-3"},
        "rise": {"name": "West", "change": "12100000", "z": "3"},
    }
    f = {"fingerprint": "r", "detector": "net_hiding_gross", "metric": "net_revenue"}
    f.update(breakdown="region", slots=sl)
    c = finding_charts._nhg(f, None, SPEC)
    assert [x.key for x in c.categories] == ["South", "West", "3 other regions", "Total"]
    assert c.categories[2].label == "₹0" and c.categories[2].value == 0
    assert "by region" in c.title


def test_a_small_rest_keeps_its_figure() -> None:
    """Option C's five others net −₹18,630 beside a ₹12.5 L part: said, not rounded to ₹0."""
    with vals.figure_style("19"):  # styles 14–19: each bar by the one money rule
        c = finding_charts._nhg(_f(pair=False), None, SPEC)
    rest = next(x for x in c.categories if x.key == "5 others")
    assert rest.label == "−₹18,630"
    # figure style 20 (#440): the bars one group, the rest in the group's lakh, still not ₹0
    c = finding_charts._nhg(_f(pair=False), None, SPEC)
    rest = next(x for x in c.categories if x.key == "5 others")
    assert rest.label == "−₹0.2 L"
