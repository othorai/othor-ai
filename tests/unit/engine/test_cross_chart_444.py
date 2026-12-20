# SPDX-License-Identifier: Apache-2.0
"""#444 (20 Dec 2026): the "Two sources disagree" chart said "Matched 0" when the finding didn't
say how many records were checked, printed that 0 bare on a percent chart, and its alt text
named the database ("no match in erp_db"). Now: no chart without the checked count, the
matched bar says what it counts, and a page shows the chart's words with each source in plain
words (`finding_charts.named`), the stored text unchanged."""

from __future__ import annotations

import json

from othor.engine import finding_charts as fc


def _f(**slots):
    return {
        "fingerprint": "abc12345",
        "detector": "cross_source",
        "money": "19000000",
        "slots": {
            "count": 37,
            "lag_days": 30,
            "noun": "orders",
            "right": "invoices in erp_db",
            "right_source": "erp_db",
            **slots,
        },
    }


def test_no_checked_count_draws_no_chart():
    assert fc._cross(_f(), None, {}) is None  # type: ignore[arg-type]
    assert fc._cross(_f(checked=12), None, {}) is None  # type: ignore[arg-type]  # fewer than 37


def test_the_matched_bar_says_what_it_counts():
    chart = fc._cross(_f(checked=400), None, {})  # type: ignore[arg-type]
    assert chart is not None
    no, matched = chart.categories
    assert (no.key, matched.key) == ("No match", "Matched")
    assert matched.label == "363 orders"
    assert "no match in erp_db" in (chart.alt_text or "")  # the run's own words keep the key


def test_a_page_names_the_source_in_plain_words():
    text = fc.build(_f(checked=400), None, {})  # type: ignore[arg-type]
    assert text and "erp_db" in text
    shown = fc.named(text, {"erp_db": "the ERP", "sales_dw": "the sales database"})
    assert "in erp_db" not in shown and "no match in the ERP" in shown
    assert json.loads(shown)["categories"] == json.loads(text)["categories"]
    assert fc.named(text, {}) == text
    assert fc.load(shown).alt_text and "the ERP" in fc.load(shown).alt_text
