# SPDX-License-Identifier: Apache-2.0
"""0.48 F3 (one figure, one place; owner 4 Dec 2026): a model writes the sentence around the
figures and the words that carry meaning, never the figures or the status words themselves.
Adversarial model outputs: a numeral it types, a status it changes, drops or adds, and stored
words' figure tokens kept out of what it sees."""

from __future__ import annotations

from othor.ai import guards
from othor.ai.slots import Slots, keep_clean, meaning_problems, problems
from othor.briefs.figures import Values, sentence
from othor.core import meaning

INPUT = "Net revenue is off track at ₹56.7 Cr against the ₹60 Cr goal. DSO was 44 d."


def _slots() -> tuple[Slots, str]:
    s = Slots()
    return s, s.text(INPUT)


def test_the_input_reaches_the_model_as_slots_and_its_status_is_noted() -> None:
    s, sent = _slots()
    assert "₹56.7 Cr" not in sent and "{n1}" in sent
    assert s.meanings == {"off track"}
    # the figures said beside "off track" need it; DSO's figure is said bare
    assert s.needs("{n1}") == {"off track"} and s.needs("{n3}") == set()


def test_a_status_the_model_changes_or_adds_drops_its_sentence() -> None:
    s, _ = _slots()
    assert "meaning-word" in problems("Net revenue is at risk at {n1}.", s)  # changed
    assert "meaning-word" in problems("DSO is on course at {n3}.", s)  # added
    assert "meaning-word" in problems("Good news: DSO held at {n3}.", s)  # added
    assert problems("Net revenue is off track at {n1} against {n2}.", s) == []


def test_a_figure_without_its_status_drops_its_sentence() -> None:
    s, _ = _slots()
    assert "dropped-meaning" in problems("Net revenue reached {n1}.", s)
    assert meaning_problems("Net revenue reached {n1}.", s) == ["dropped-meaning"]
    assert problems("DSO was {n3}.", s) == []  # said bare in the input: no status needed


def test_a_numeral_the_model_types_itself_is_dropped() -> None:
    s, _ = _slots()
    text, dropped = keep_clean(
        "Net revenue is off track at {n1}. It needs ₹3.3 Cr more. DSO was {n3} d.", s
    )
    assert dropped == 1
    assert text == "Net revenue is off track at ₹56.7 Cr. DSO was 44 d."


def test_a_direction_in_other_words_stays_a_direction_the_computed_signs_check() -> None:
    s = Slots()
    s.text("South · down ₹1.4 Cr.")
    # "fell" says the same direction as "down": the status check lets it through, and the
    # contradiction guard (against the computed signs) decides directions
    assert problems("South fell {n1}.", s) == []
    result = guards.Computed(signs=(("South", -1),))
    assert guards.contradiction("South rose {n1}.", result) == "direction"


def test_the_figure_check_drops_a_status_the_facts_dont_say() -> None:
    vals = Values()
    vals.note("Net revenue · Off track · ₹56.7 Cr against the ₹60 Cr goal")
    assert sentence("Net revenue is off track at ₹56.7 Cr.", vals) is not None
    assert sentence("Net revenue is on course at ₹56.7 Cr.", vals) is None
    assert sentence("Net revenue is at ₹57 Cr.", vals) is None  # a figure it rounded itself
    # money at stake is not a status
    assert meaning.status("₹1.4 Cr at risk; what it puts at risk") == set()


def test_meaning_grounded() -> None:
    given = {"goal": "Off track · at today’s pace ₹56.7 Cr against the ₹60 Cr goal"}
    assert guards.meaning_grounded("The goal is off track.", given)
    assert not guards.meaning_grounded("The goal is on track.", given)
    assert not guards.meaning_grounded("It is within its usual range.", given)


def test_stored_figure_tokens_never_reach_a_model() -> None:
    stored = {
        "title": "DSO is 44 d",
        "tokens": {
            "figs": {"{fig:text.1}": {"kind": "values.text", "args": ["days", "43.7812"]}},
            "at": [[["title"], "DSO is {fig:text.1}"]],
        },
    }
    clean = guards.without_tokens({"finding": stored})
    assert clean == {"finding": {"title": "DSO is 44 d"}}
    # a token's raw argument is never a figure the model may write
    assert not guards.numbers_grounded("DSO is 43.7812 days", {"finding": stored})
    assert guards.numbers_grounded("DSO is 44 days", {"finding": stored})
