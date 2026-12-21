# SPDX-License-Identifier: Apache-2.0
"""0.61.1 fixes (figure style 20, brief rules 19): #440 a move's parts and total one group, in
its words and on its chart; #452 no two-sources chart when every record checked is unmatched;
#453 a pile-up's limit and band one group; #455 a no-money card's age and a two-systems card's
grey line; #456 chart A's group in lakh while every band is under ₹1 Cr. A run sealed before
keeps its words and charts."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.briefs import also, rules, values
from othor.engine import finding_charts as fc
from othor.engine import sweep_charts as sc
from othor.engine import sweep_text

SPEC = {"metrics": {"net_revenue": {"name": "Net revenue", "unit": "inr"}}}


def _nhg() -> dict:
    return {
        "detector": "net_hiding_gross",
        "metric": "net_revenue",
        "fingerprint": "f",
        "slots": {
            "net": "-1900000",
            "previous": "2026-09-01",
            "period": "2026-10-01",
            "fall": {"name": "South", "change": "-14000000"},
            "rise": {"name": "West", "change": "12100000"},
            "contributions": {"South": "-14000000", "West": "12100000", "North": "0"},
        },
    }


def test_440_the_parts_and_their_total_are_one_group_in_words_and_chart():
    line = sweep_text._nhg(_nhg(), SPEC)["line"]
    assert "moved −₹0.19 Cr from September to October: South −₹1.40 Cr, West +₹1.21 Cr." in line
    chart = fc._nhg(_nhg(), None, SPEC)  # type: ignore[arg-type]
    assert chart is not None
    labels = {c.key: c.label for c in chart.categories}
    assert (labels["South"], labels["West"], labels["Total"]) == (
        "−₹1.40 Cr", "+₹1.21 Cr", "−₹0.19 Cr",
    )  # fmt: skip
    with values.figure_style("19"):  # a night made before keeps each by the one money rule
        old = fc._nhg(_nhg(), None, SPEC)  # type: ignore[arg-type]
    assert {c.key: c.label for c in old.categories}["Total"] == "−₹19 L"


def _cross(checked: int) -> dict:
    return {
        "fingerprint": "abc12345",
        "detector": "cross_source",
        "money": "19000000",
        "slots": {"count": 37, "checked": checked, "lag_days": 30, "noun": "orders",
                  "right": "invoices in erp_db", "right_source": "erp_db"},
    }  # fmt: skip


def test_452_no_chart_when_every_record_checked_is_unmatched():
    assert fc._cross(_cross(37), None, {}) is None  # type: ignore[arg-type]
    assert fc._cross(_cross(400), None, {}) is not None  # type: ignore[arg-type]
    with values.figure_style("19"):
        kept = fc._cross(_cross(37), None, {})  # type: ignore[arg-type]
    assert kept is not None and kept.categories[1].label == "0 orders"


ART = {
    "detector": "process_artefact",
    "series": ["threshold|approval_limit"],
    "metric": "approval_limit",
    "reason": "below materiality",
    "q_value": "0.001",
    "slots": {"limit": "500000", "band": "50000", "below": 21, "above": 1, "events": 288,
              "label": "discount approval limit"},
}  # fmt: skip
COUNTS = [30, 28, 25, 22, 18, 14, 12, 21, 1, 3, 2, 2, 1, 0]
BINS = {"erp": {"bins": [{"key": "approval_limit", "band": "50000", "from": "100000",
                          "counts": COUNTS}]}}  # fmt: skip


def test_453_a_pileups_limit_and_band_are_one_group():
    (got,) = sc.also_found([ART], {"metrics": {}}, None, BINS)
    assert got["title"] == "21 landed just under the ₹5 L discount approval limit"
    assert got["line"].startswith("21 in the ₹0.5 L under it and 1 just over it")
    assert "50,000" not in got["line"]
    chart = got["charts"][0]
    assert "₹0.5 L band" in chart.title and "50,000" not in (chart.alt_text or "")
    assert chart.categories[7].key == "₹4.5 L" and chart.categories[0].key == "₹1 L"
    with values.figure_style("19"):
        (old,) = sc.also_found([ART], {"metrics": {}}, None, BINS)
    assert old["line"].startswith("21 in the ₹50,000 under it")


TWO = {
    "fingerprint": "fp-two",
    "detector": "cross_source",
    "metric": "rev_vs_mis",
    "status": "open",
    "state": "needs_confirmation",
    "change": "New",
    "money": "581000",
    "slots": {"a": "net revenue in erp_db", "b": "net revenue in mis_weekly", "grain": "week",
              "period": "2026-10-19", "unit": "inr"},
}  # fmt: skip
TWO_SPEC = {
    "metrics": {"rev_vs_mis": {"name": "Net revenue", "unit": "inr"}},
    "sources": {"erp_db": {"kind": "mysql"}, "mis_weekly": {"kind": "sheets"}},
}


def test_455_a_two_systems_cards_grey_line_never_repeats_its_title():
    (it,) = also.items(TWO_SPEC, {"scope": {}}, dt.date(2026, 10, 26), [TWO], [], None, 5)
    assert "differ by ₹5.81 L" in it["title"]
    assert "₹5.81 L" not in it["line"] and "mismatch between two systems" in it["line"]
    with rules.brief_rules("18"):  # an issue made by 0.61.0 keeps its line
        (old,) = also.items(TWO_SPEC, {"scope": {}}, dt.date(2026, 10, 26), [TWO], [], None, 5)
    assert old["line"].startswith("₹5.81 L between the two")


def _pileup(version: dict, day: dt.date) -> dict:
    (it,) = also.items({"metrics": {}}, version, day, [], [], {"results": [ART], "probes": BINS}, 4)
    return it


def test_455_a_no_money_card_says_how_long_it_has_been_there():
    day = dt.date(2026, 10, 26)
    first = _pileup({"scope": {}}, day)
    assert (first["change"], first["since"]) == ("New", "2026-10-26")
    seen = {"scope": {}, "previous_also": [{"fingerprint": first["fingerprint"],
                                            "since": "2026-10-20"}]}  # fmt: skip
    again = _pileup(seen, day)
    assert (again["change"], again["since"]) == ("Open · day 7", "2026-10-20")
    with rules.brief_rules("18"):  # as 0.61.0 made it: no tag, no since
        old = _pileup(seen, day)
    assert old["change"] == "" and "since" not in old


def test_455_the_pdf_tags_a_state_in_the_pages_words():
    from othor.web import brief_pdf

    assert brief_pdf._state("needs_confirmation", None) == "Check this"
    assert brief_pdf._state("measured", None) == "Fact"
    assert brief_pdf._state("assessed", "high") == "Very likely"


def test_456_chart_a_is_in_lakh_while_every_band_is_under_a_crore():
    from othor.core.numbers import N

    under = N.group([N.money(Decimal(x)) for x in ("6330000", "3320000")])
    assert under == ["₹63.3 L", "₹33.2 L"]
    over = N.group([N.money(Decimal(x)) for x in ("2100000", "10900000", "500000")])
    assert over == ["₹0.21 Cr", "₹1.09 Cr", "₹0.05 Cr"]  # a band at ₹1 Cr and over: crore


def test_the_briefs_sentences_take_the_fonts_own_hyphen():
    """'On-time' read with a wide hyphen: Inter's tabular figures (the body's
    `font-variant-numeric: tabular-nums`) swap the hyphen for a tabular one 1.4× as wide; the
    brief's sentences use the font's own widths."""
    import re
    from pathlib import Path

    from fontTools.ttLib import TTFont

    root = Path(__file__).resolve().parents[3]
    font = TTFont(root / "othor/web/static/fonts/ttf/Inter-400.ttf")
    gsub = font["GSUB"].table
    tnum = {
        k: v
        for fr in gsub.FeatureList.FeatureRecord
        if fr.FeatureTag == "tnum"
        for li in fr.Feature.LookupListIndex
        for st in gsub.LookupList.Lookup[li].SubTable
        for k, v in (getattr(st, "mapping", None) or {}).items()
    }
    assert tnum.get("hyphen") == "hyphen.tf"  # why the rule is needed
    css = (root / "othor/web/styles/components.css").read_text()
    m = re.search(r"\.brief-title, \.brief-line, [^{]*\{\s*font-variant-numeric: normal;", css)
    assert m and ".brief-item .title" in m.group(0) and ".brief-card .headline" in m.group(0)


def test_458_the_values_on_a_line_chart_are_one_group():
    """#458 (100 nights, 21 Dec 2026): What's ahead's chart wrote '₹5.23 Cr' (its high) beside
    '₹4.3 Cr' (its low): each value on its own. Now one group: '₹4.30 Cr'."""
    from othor.charts.spec import ChartSpec, Period, Series, Unit
    from othor.charts.svg import render_svg

    days = [f"2026-{m:02d}-01" for m in range(1, 8)]
    actual = tuple(zip(days, (4.6, 5.23, 4.9, 4.3, 4.5, 4.75, 4.75), strict=True))
    spec = ChartSpec(
        id="ahead:net_revenue:month:2026-08-01",
        kind="line",
        title="Net revenue · what's ahead",
        alt_text="Net revenue",
        unit=Unit("currency", "INR", "cr", 2),
        period=Period("month", days[0], "2026-08-01"),  # type: ignore[arg-type]
        series=(
            Series("actual", "Actual", "neutral", actual),
            Series("forecast", "Forecast", "positive",
                   (("2026-07-01", 4.75), ("2026-08-01", 4.77)), style="dotted"),
        ),
    )  # fmt: skip
    svg = render_svg(spec, (640, 240))
    assert ">₹5.23 Cr<" in svg and ">₹4.30 Cr<" in svg  # the high and the low, one group
    assert ">₹4.3 Cr<" not in svg


def test_the_short_side_is_never_a_token_in_other_sentences():
    """Brief rules 19's short side ("below", "above") is a plain word: recorded as a token it
    was marked in every stored sentence that says "above" ("alert above 8", "72% above its
    forecast"), found in the 1 Nov golden."""
    from othor.briefs import tiles
    from othor.core import figtrace

    with figtrace.recording() as rec:
        assert tiles.range_words("40%", "above", short=True) == "40% above"
        assert tiles.range_words("40%", "above") == "40% above its usual range"
    assert "above" not in rec.seen and "above its usual range" in rec.seen
