# SPDX-License-Identifier: Apache-2.0
"""0.43.3 leftovers from the 1 Dec live check: the findings card never says "8 new, 0 still
open."; no one-off or drill-in question is offered for a catch-all bucket ("Is Other's drop a
one-off?")."""

from __future__ import annotations

import pytest

from othor.tools.answers import catch_all
from othor.tools.read import new_and_open


@pytest.mark.parametrize(
    ("new", "old", "said"),
    [
        (8, 0, "All 8 are new."),
        (1, 0, "It is new since the night before."),
        (0, 5, "None is new: all 5 were already open."),
        (0, 1, "It was already open before last night."),
        (3, 4, "3 new; 4 were already open before last night."),
        (3, 1, "3 new; 1 was already open before last night."),
    ],
)
def test_new_and_open_in_words(new: int, old: int, said: str) -> None:
    assert new_and_open(new, old) == said
    assert "0 still open" not in said


@pytest.mark.parametrize(
    "name", ["Other", "Others", "Others (12)", "Unknown", "(blank)", "", "N/A"]
)
def test_a_catch_all_bucket_names_no_one(name: str) -> None:
    assert catch_all(name)


@pytest.mark.parametrize(
    "name", ["South", "Key", "Ravira Exports", "Other Mills Ltd", "Small business"]
)
def test_a_real_part_is_no_catch_all(name: str) -> None:
    assert not catch_all(name)


def test_next_steps_never_repeat_the_question_asked() -> None:
    from othor.chat import chips

    got = chips.not_asked(
        [
            chips.ask("What did Sweep find?", "findings"),
            chips.ask("Why did Active customers move?", "why_changed"),
            chips.open_("Open the largest finding", "/sweep/finding/x"),
            chips.open_("See all 8 in Sweep", "/sweep"),
            chips.ask("How did we do last month?", "why_changed"),
        ],
        "What did Sweep find last night?",
    )
    assert [c["text"] for c in got] == [
        "Why did Active customers move?",
        "Open the largest finding",
        "See all 8 in Sweep",
    ]


def test_a_list_card_leads_with_its_own_summary() -> None:
    from othor.chat.turn import code_lead

    card = {"tool": "findings", "lines": ["14 customers …"], "data": {"lead": "8 findings …"}}
    assert code_lead(card) == "8 findings …"
