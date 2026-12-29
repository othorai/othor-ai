# SPDX-License-Identifier: Apache-2.0
"""#362 (0.56.2): words found on the sample's 12 Oct night (USD, New York time).

The brief email said "Measured" / "Assessed" where the app says "Fact" / "Likely": the state's
words now come from one function for the app, the email and its text part. A number's chart on
the Business Model page said "last 12 days to 2026-10-11": its words are the brief tile's own."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest

from othor.core import fmt


@pytest.mark.parametrize(
    ("state", "conf", "word"),
    [
        ("measured", None, "Fact"),
        ("assessed", "high", "Very likely"),
        ("assessed", "Medium", "Likely"),
        ("assessed", "Low", "Possible"),
        ("assessed", None, "Likely"),
        ("needs_confirmation", None, "Check this"),
        ("not_determinable", None, "Unclear"),
    ],
)
def test_one_set_of_words_for_a_findings_state(state: str, conf: str | None, word: str) -> None:
    assert fmt.state_word(state, conf) == word


def test_the_exact_term_stays_behind_the_word() -> None:
    assert fmt.state_term("measured") == "Measured"
    assert fmt.state_term("assessed", "high") == "Assessed · High"
    assert fmt.state_word("something_else") == ""


def test_the_brief_email_says_the_apps_words() -> None:
    from othor.mail.messages import env

    t = env.from_string(
        '{% import "_email.html" as e %}'
        '{{ e.state_tag("measured", none) }}|{{ e.state_tag("assessed", "High") }}'
        '|{{ e.state_tag("not_determinable", none) }}|{{ e.state_tag("needs_confirmation", none) }}'
    )
    html = t.render()
    assert "Measured<" not in html and "Assessed" not in html.split('title="')[0]
    for w in ("Fact", "Very likely", "Unclear", "Check this"):
        assert f">{w}<" in html


def test_the_email_text_part_says_the_apps_words() -> None:
    from othor.mail import messages

    assert not hasattr(messages, "STATES")  # the old second copy of the words is gone


def test_the_business_model_chart_says_the_date_as_the_brief_does() -> None:
    from othor.engine.store import Point
    from othor.web import ontology_view

    pts = [
        Point("overdue", "day", "", None, dt.date(2026, 9, 30) + dt.timedelta(days=i), Decimal(i))
        for i in range(12)
    ]
    rd = SimpleNamespace(
        spec={
            "metrics": {
                "overdue": {
                    "name": "Overdue amount",
                    "unit": "count",
                    "grain": "day",
                    "kind": "stock",
                }
            }
        },
        files=None,
        points=pts,
        record=[],
    )
    spec = ontology_view.panel_chart(rd, "overdue")  # type: ignore[arg-type]
    assert spec is not None
    assert "2026-10-11" not in spec.alt_text
    # #470 (figure style 21): a chart in words never reads as a total ("each day, 12 days to")
    assert spec.alt_text.startswith("Overdue amount each day, 12 days to 11 Oct")
