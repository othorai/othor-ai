# SPDX-License-Identifier: Apache-2.0
"""0.43.3 (owner, 1 Dec 2026, indigodemo's Leadership brief): "Order value came in 69% above its
forecast for the week of 23 Nov" showed an empty chart area. The item's line needs three periods
with a forecast of record; with fewer, rules 9 draws the period's range bar (range expected,
expected value, where it came in) from the finding's own slots; an issue made by rules 8 keeps
no chart (replay). A brief item with no chart has no chart area at all."""

from __future__ import annotations

from othor.briefs import rules
from othor.briefs.assemble import breach_chart
from othor.charts.svg import render_svg
from othor.engine.finding_charts import load
from othor.engine.sweep_charts import breach_range
from othor.web.templating import templates

SPEC = {"metrics": {"order_value": {"name": "Order value", "unit": "inr"}}}
F = {
    "fingerprint": "fb1",
    "detector": "forecast_breach",
    "metric": "order_value",
    "slots": {
        "grain": "week",
        "period": "2026-11-23",
        "actual": "4230000",
        "point": "2500000",
        "lower": "2100000",
        "upper": "2900000",
        "unit": "inr",
    },
}


def test_the_range_bar_from_the_findings_slots() -> None:
    c = breach_range(F, SPEC)
    assert c is not None and c.kind == "range_bar"
    cats = {x.key: x for x in c.categories}
    assert (cats["low"].value, cats["high"].value, cats["expected"].value) == (
        2100000.0,
        2900000.0,
        2500000.0,
    )
    assert cats["low"].label.startswith("₹") and cats["high"].label.startswith("₹")
    actual = c.annotations[0]
    assert actual.value == 4230000.0 and "₹" in (actual.label or "")
    assert actual.role == "negative"  # above its range, the bad way (no good news set)
    svg = render_svg(c, (520, 150))
    assert "<circle" in svg and "stroke-dasharray" in svg  # expected dot, actual line


def test_no_range_bar_without_the_slots_or_for_a_goal() -> None:
    assert breach_range({**F, "slots": {**F["slots"], "lower": None}}, SPEC) is None
    assert breach_range({**F, "slots": {**F["slots"], "kind": "goal"}}, SPEC) is None


def test_rules_9_draws_it_and_rules_8_replays_without_it() -> None:
    with rules.brief_rules("9"):
        got = breach_chart(F, SPEC, [], [])  # no forecasts of record: no line
    assert got is not None and load(got).kind == "range_bar"
    with rules.brief_rules("8"):
        assert breach_chart(F, SPEC, [], []) is None  # as it was made


def _item(**kw):
    base = {
        "rank": 2,
        "label": "Forecast breach",
        "money": "₹17.3 L",
        "state": "measured",
        "confidence": None,
        "change_tag": ("new", "New"),
        "title": "Order value came in 69% above its forecast for the week of 23 Nov",
        "line": "",
        "consequence": None,
        "link": "",
        "fingerprint": "fb1",
        "chart_spec": None,
        "rows": None,
        "reads": "",
        "stale": False,
    }
    return {**base, **kw}


def test_an_item_with_no_chart_has_no_chart_area() -> None:
    t = templates.env.from_string(
        '{% from "components/brief.html" import brief_item %}{{ brief_item(i, "/x", "/y") }}'
    )
    bare = t.render(i=_item())
    assert "no-visual" in bare and 'class="chart visual"' not in bare
    assert 'class="records visual"' not in bare and "has-visual" not in bare
    drawn = t.render(i=_item(chart_spec=breach_range(F, SPEC)))
    assert "has-visual" in drawn and 'class="chart visual"' in drawn and "<svg" in drawn
