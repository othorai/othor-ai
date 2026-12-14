# SPDX-License-Identifier: Apache-2.0
"""Home review (owner, 7 Dec 2026): the pieces behind items 2–20 and their principles, each
checked on its own (the page itself in tests/web/test_home_web.py)."""

from __future__ import annotations

import re
from types import SimpleNamespace

from othor.charts.svg import _box, _hit, render_svg
from othor.connectors.naming import spoken
from othor.engine.sweep_charts import breach_range
from othor.ontology.size_numbers import figure_of
from othor.web.home_view import _card_meta
from othor.web.lights_view import _said_once
from othor.web.templating import templates
from othor.web.weather_view import _named, shown_label


def _src(name: str, kind: str = "postgres", display_name: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(name=name, kind=kind, display_name=display_name)


def test_a_source_is_said_in_plain_words_never_by_its_key() -> None:
    assert spoken(_src("erp_db")) == "the ERP"
    assert spoken(_src("crm_prod")) == "the CRM"
    assert spoken(_src("sales_dw")) == "the sales database"
    assert spoken(_src("erp_db", display_name="Tally ERP")) == "Tally ERP"
    assert spoken(_src("budget", kind="gsheets")) == "the spreadsheet"
    assert "_" not in spoken(_src("db1"))


def test_eight_briefs_with_the_same_news_are_one_line() -> None:
    same = [f"Brief {i}: not sent yet" for i in range(8)]
    assert _said_once(same) == ["All 8: not sent yet"]
    mixed = ["Leadership: sent", "South: not sent yet"]
    assert _said_once(mixed) == mixed
    assert _said_once(["Leadership: sent"]) == ["Leadership: sent"]


def test_a_week_is_named_once() -> None:
    assert _named("Week of 2 Nov", "2–8 Nov") == {"name": "2–8 Nov", "dates": ""}
    assert _named("This week", "2–8 Nov") == {"name": "This week", "dates": "2–8 Nov"}
    assert shown_label("Limited view") == "Hard to call"
    assert shown_label("Clear") == "Clear"


def test_a_quiet_cards_line_starts_with_its_time() -> None:
    assert _card_meta("", "goes out at 6:00 AM") == "Goes out at 6:00 AM"
    assert _card_meta("4 findings", "goes out at 6:00 AM") == "4 findings · goes out at 6:00 AM"


def test_a_share_says_what_it_is_of() -> None:
    fp = ["", "12%", "of net revenue in the last 12 months, the largest"]
    assert figure_of(fp) == "of net revenue"
    assert figure_of(["", "12%", "a share"]) == ""
    assert figure_of(["12%"]) == ""


def _labels(svg: str) -> list[tuple[float, float, str, str]]:
    out = []
    for m in re.finditer(
        r'<text x="([\d.]+)" y="([\d.]+)"[^>]*text-anchor="(\w+)"[^>]*>([^<]*)<', svg
    ):
        out.append((float(m[1]), float(m[2]), m[3], m[4]))
    return out


def test_a_narrow_range_never_draws_its_ends_on_top_of_each_other() -> None:
    f = {
        "fingerprint": "fb1",
        "detector": "forecast_breach",
        "metric": "order_value",
        "slots": {
            "grain": "week",
            "period": "2026-11-23",
            "actual": "25000000",
            "point": "46900000",
            "lower": "46400000",
            "upper": "47500000",
            "unit": "inr",
        },
    }
    c = breach_range(f, {"metrics": {"order_value": {"name": "Order value", "unit": "inr"}}})
    assert c is not None
    cats = {x.key: x for x in c.categories}
    svg = render_svg(c, (360, 150))
    ends = [t for t in _labels(svg) if t[3] in (cats["low"].label, cats["high"].label)]
    assert len(ends) == 2
    a, b = (_box(x, y, s, 11, anc) for x, y, anc, s in ends)
    assert not _hit(a, b)


def test_the_sweep_tags_are_plain_words_with_the_exact_term_behind() -> None:
    m = templates.env.from_string(
        '{% from "components/tags.html" import state_tag, change_tag %}'
        "{{ state_tag('measured') }}|{{ state_tag('assessed', 'High') }}|"
        "{{ state_tag('needs_confirmation') }}|{{ change_tag('open', 4) }}"
    ).render()
    for word in (">Fact<", ">Very likely<", ">Check this<", ">Day 4<"):
        assert word in m
    for old in (">Measured<", ">Assessed", ">Needs confirmation<", "Open · day"):
        assert old not in m
    assert 'title="' in m  # the exact term, one hover away


def test_a_rows_link_says_only_what_the_sentence_doesnt() -> None:
    from othor.web.todo_view import _labelled

    goal = {
        "title": "Net revenue FY27 · at today’s pace ₹56.7 Cr against the ₹60 Cr goal "
        "(likely range ₹54.1–59.2 Cr) · 5% likely",
        "href": "/ontology#goals",
        "goal": True,
    }
    one = [{"title": "South fell ₹1.4 Cr", "href": "/x", "goal": False}]
    two = [dict(one[0]), {"title": "West rose", "href": "/y", "goal": False}]
    _labelled([goal])
    _labelled(one)
    _labelled(two)
    assert goal["label"] == "Likely range ₹54.1–59.2 Cr · 5% likely"
    assert one[0]["label"] == "See the finding"
    assert [w["label"] for w in two] == ["See finding 1", "See finding 2"]
