# SPDX-License-Identifier: Apache-2.0
"""Broken relationship 3 (0.43.1, the 100-night test): "decoupled on" slid 27 Jul → 7 Sep →
14 Sep for one open item, because a night with no break found took the week 8 weeks back. Now a
night without a break gives no date (the words say the two have been drifting apart), an open
item keeps the date it opened with, and "tracked … for N weeks" is the measured stretch. A run
made by version 2 keeps its words, so it replays as made."""

from __future__ import annotations

import datetime as dt

from othor.engine import findings
from othor.engine.sweep_text import words
from tests.unit.engine.test_leaving_findings import _r

D = dt.date
SPEC = {
    "metrics": {
        "freight": {"name": "Freight", "unit": "inr"},
        "metres_dispatched": {"name": "Metres dispatched", "unit": "metres"},
    }
}
SLOTS = {
    "r_before": "0.78",
    "r_after": "-0.03",
    "weeks_before": 20,
    "weeks_after": 7,
    "ratio_before": "4.2",
    "ratio_after": "4.5",
    "ratio_change": "0.08",
    "money_per_month": "150000",
}


def _pair(version: str, brk: str | None, together: int = 33):
    r = _r(
        detector="broken_relationship",
        metric="freight",
        series="freight|week||",
        slots={**SLOTS, "break": brk},
    )
    if version == "3":  # the slots version 3 adds
        r.slots = {**r.slots, "from": brk or "2026-09-07", "weeks_together": together}
    r.version = version
    r.entities = ["freight", "metres_dispatched"]
    return r


def test_a_night_without_a_break_gives_no_date():
    (f,) = findings.build([_pair("3", None)], [], D(2026, 10, 1))
    w = words(f, SPEC)
    assert w["title"] == "Freight and metres dispatched have been drifting apart over recent weeks"
    assert "decoupled" not in w["title"] and "week of" not in w["question"]


def test_an_open_item_keeps_the_date_it_opened_with():
    first = findings.build([_pair("3", "2026-09-14")], [], D(2026, 10, 18))
    assert "since" not in first[0]["slots"]
    later = findings.build([_pair("3", "2026-09-21")], first, D(2026, 10, 25))
    assert later[0]["slots"]["break"] == "2026-09-21"  # tonight's own, as measured
    assert later[0]["slots"]["since"] == "2026-09-14"
    t = words(later[0], SPEC)["title"]
    assert t == "Freight tracked metres dispatched for 33 weeks, then decoupled on 14 Sep"
    none = findings.build([_pair("3", None)], later, D(2026, 11, 1))
    assert words(none[0], SPEC)["title"].endswith("decoupled on 14 Sep")


def test_an_item_opened_without_a_date_takes_the_first_break_found():
    first = findings.build([_pair("3", None)], [], D(2026, 10, 1))
    later = findings.build([_pair("3", "2026-09-14")], first, D(2026, 10, 8))
    assert "since" not in later[0]["slots"]
    assert words(later[0], SPEC)["title"].endswith("decoupled on 14 Sep")


def test_version_2_keeps_its_words():
    first = findings.build([_pair("2", "2026-07-27")], [], D(2026, 9, 1))
    later = findings.build([_pair("2", "2026-09-07")], first, D(2026, 10, 15))
    assert "since" not in later[0]["slots"]
    t = words(later[0], SPEC)["title"]
    assert t == "Freight tracked metres dispatched for 20 weeks, then decoupled on 7 Sep"
    # a version 3 night after a version 2 one doesn't carry the version 2 date (it may have slid)
    v3 = findings.build([_pair("3", "2026-09-14")], later, D(2026, 10, 22))
    assert "since" not in v3[0]["slots"]


def test_0435_each_amount_reads_in_its_own_unit():
    """0.43.5 (owner, 2 Dec 2026): below a lakh an amount reads in full, so the month stays
    "₹81,437 / month" beside "₹9.77 L a year", never "₹0.81 L / month"."""
    from othor.engine.sweep_text import money_tag

    f = {
        "detector": "broken_relationship",
        "money": "977244",
        "slots": {"money_per_month": "81437"},
    }
    assert money_tag(f) == "₹81,437 / month · ₹9.77 L a year"
    f = {
        "detector": "broken_relationship",
        "money": "1800000",
        "slots": {"money_per_month": "150000"},
    }
    assert money_tag(f) == "₹1.5 L / month · ₹18 L a year"


def test_0435_a_run_sealed_before_figure_style_7_keeps_its_header():
    from othor.briefs.values import figure_style
    from othor.engine.sweep_text import money_tag

    f = {
        "detector": "broken_relationship",
        "money": "977244",
        "slots": {"money_per_month": "81437"},
    }
    with figure_style("6"):
        assert money_tag(f) == "₹81,437 / month · ₹9.77 L a year"


def test_a_pair_is_named_in_its_own_order_390():
    """#390 (Sunny Oak): "Freight moves with cases shipped" broke when freight moved, and the
    item asked "What changed in cases shipped …?": the stored finding keeps its entities sorted
    by name, and the words took the first. Figure style 18: the pair's own order."""
    from othor.briefs.values import figure_style

    spec = {
        "metrics": {
            "freight": {"name": "Freight", "unit": "inr"},
            "cases_shipped": {"name": "Cases shipped", "unit": "count"},
        }
    }
    r = _pair("3", "2026-09-14")
    r.entities = ["freight", "cases_shipped"]
    (f,) = findings.build([r], [], D(2026, 10, 18))
    assert f["entities"] == ["cases_shipped", "freight"]  # stored by name
    w = words(f, spec)
    assert w["title"] == "Freight tracked cases shipped for 33 weeks, then decoupled on 14 Sep"
    assert w["question"]["text"] == "What changed in freight in the week of 14 Sep?"
    assert "Freight per unit is up" in w["line"]
    with figure_style("17"):  # a run made before keeps its words
        old = words(f, spec)
    assert old["question"]["text"] == "What changed in cases shipped in the week of 14 Sep?"
