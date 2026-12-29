# SPDX-License-Identifier: Apache-2.0
"""The brief PDF's Action plan (0.43.1, the 100-night run: nights 066–068 and 094–097 had a row
split across two pages): a row never splits, and the heading stays with the first row."""

from __future__ import annotations

import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[3] / "othor" / "web" / "pdf" / "brief.html").read_text()


def _rule(selector: str) -> str:
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", SRC)
    assert m, selector
    return m.group(1)


def test_an_action_row_never_splits_and_the_heading_keeps_with_it() -> None:
    assert "break-inside: avoid" in _rule("table.actions tr")
    assert "break-after: avoid" in _rule(".actions-h")
    assert '<p class="caps actions-h">Action plan</p>' in SRC
    assert '<table class="actions">{% for a in actions %}' in SRC


def test_a_steps_tag_reads_as_its_items() -> None:
    """#338 (nights 007 and 073): the item said 'Back again', its step in the Action plan 'Came
    back' (the PDF printed the stored tag). The shown actions (`words.actions`, read by the page,
    the email and the PDF) carry the tag in the words an item shows; the stored issue keeps its
    own."""
    from othor.briefs import words
    from othor.core import fmt

    body = {
        "actions": [
            {"text": "Call Navika.", "status": "Came back"},
            {"text": "Find ₹3.3 Cr more.", "status": "Off track"},
            {"text": "Ask Priya.", "status": "Open · day 4"},
            {"text": "Watch it."},
        ]
    }
    got = words.actions(body, None)
    assert [a.get("status") for a in got] == ["Back again", "Off track", "Open · day 4", None]
    assert body["actions"][0]["status"] == "Came back"  # the stored issue is never edited
    assert fmt.change_word("Came back") == "Back again"


def test_every_shown_action_comes_through_the_one_words_step() -> None:
    """#338: the page, the email and the PDF read an issue's actions only through
    `words.actions`, so a tag is said one way everywhere."""
    root = Path(__file__).resolve().parents[3] / "othor"
    assert "issue_actions(body, prose)" in (root / "mail" / "delivery.py").read_text()
    # 0.53.2 (Home speed): Home reads the stored actions alone, through the same step
    assert "words.actions(" in (root / "web" / "todo_view.py").read_text()
    assert '"actions": m.actions' in (root / "web" / "brief_pdf.py").read_text()


def test_also_worth_a_look_heading_keeps_with_its_first_card() -> None:
    """#454 (100 nights, 20 Dec 2026): the caps heading sat alone at page 1's foot, its cards on
    page 2; each card avoids a split, so the heading must avoid a break after it."""
    assert "break-after: avoid" in _rule(".also-h")
    assert '<p class="caps also-h">Also worth a look' in SRC
