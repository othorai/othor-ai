# SPDX-License-Identifier: Apache-2.0
"""0.43.2: the 19 Nov "update on numbers" conversation as it reads now: no raw dict on screen,
"1 month", no "no finished run yet" card under a run's numbers, no bare card."""

from __future__ import annotations

from othor.chat import stored


def test_a_dict_stored_as_text_reads_as_its_words() -> None:
    raw = "{'kind': 'history', 'text': '1 months of history'}"
    assert stored.clean_value(raw) == "1 month of history"
    assert stored.clean_value("₹4.77 Cr") == "₹4.77 Cr"
    assert stored.clean_value("3 months of history") == "3 months of history"


def test_the_cards_of_the_19_nov_answer() -> None:
    numbers = {
        "tool": "numbers",
        "title": "Your numbers, as of the last run",
        "facts": [
            ["Net revenue", "₹4.77 Cr"],
            ["Compared", "{'kind': 'history', 'text': '1 months of history'}"],
        ],
    }
    no_run = {
        "tool": "metric",
        "title": "revenue",
        "empty": "There's no finished run yet: the first one makes these numbers.",
    }
    bare = {"tool": "metric", "title": "Export revenue"}
    out = stored.shown([numbers, no_run, bare])
    assert [c["title"] for c in out] == ["Your numbers, as of the last run"]
    assert out[0]["facts"][1] == ["Compared", "1 month of history"]
