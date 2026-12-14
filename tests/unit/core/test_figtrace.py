# SPDX-License-Identifier: Apache-2.0
"""0.48 F3: stored words keep their figures and meaning words as tokens, filled again at display
through today's one formatter (`othor.core.figtrace`)."""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from othor.briefs import values
from othor.core import figtrace


def _goal_line() -> tuple[str, figtrace.Rec]:
    with figtrace.recording() as rec:
        line = (
            "Net revenue FY27 · "
            + values.goal_words("inr", Decimal("567000000"), Decimal("600000000"))
            + " · "
            + values.word("goal.off")
        )
    return line, rec


def test_a_text_keeps_its_figures_and_meaning_words_as_tokens() -> None:
    line, rec = _goal_line()
    assert line == "Net revenue FY27 · at today’s pace ₹56.7 Cr against the ₹60 Cr goal · Off track"
    got = figtrace.tokenise({"text": line}, rec)
    assert got is not None
    ((place, tpl),) = got["at"]
    assert place == ["text"]
    assert tpl == "Net revenue FY27 · {fig:goal_words.1} · {word:goal.off}"
    fig = got["figs"]["{fig:goal_words.1}"]
    # value, unit and kind, and the formatter's own arguments to write it again
    assert (fig["kind"], fig["unit"], fig["value"]) == (
        "values.goal_words",
        "inr",
        {"d": "567000000"},
    )
    assert figtrace.fill(tpl, got["figs"]) == line


def test_the_outermost_figure_is_one_token() -> None:
    line, rec = _goal_line()
    got = figtrace.tokenise({"t": line}, rec)
    assert got is not None and "{fig:goal_figure" not in got["at"][0][1]


def test_a_stored_text_shows_todays_formatter(monkeypatch: pytest.MonkeyPatch) -> None:
    """A later fix to the formatter reaches words stored before it: the stored text never
    changes, the shown one does."""
    line, rec = _goal_line()
    body = {"goals": [{"text": line}]}
    body["tokens"] = figtrace.tokenise(body, rec)
    stored = copy.deepcopy(body)
    monkeypatch.setitem(
        figtrace.RENDERERS, "values.goal_words", lambda u, p, t: f"heading for {values.text(u, p)}"
    )
    monkeypatch.setitem(figtrace.WORDS, "goal.off", "Off course")
    shown = copy.deepcopy(body)
    figtrace.shown(shown, unless_changed=stored)
    assert shown["goals"][0]["text"] == "Net revenue FY27 · heading for ₹56.7 Cr · Off course"
    assert body == stored  # nothing stored changed


def test_a_text_a_later_step_wrote_again_is_kept() -> None:
    line, rec = _goal_line()
    body = {"title": line}
    body["tokens"] = figtrace.tokenise(body, rec)
    stored = copy.deepcopy(body)
    body["title"] = "Written again by a later step"
    figtrace.shown(body, unless_changed=stored)
    assert body["title"] == "Written again by a later step"


def test_two_calls_that_write_alike_are_left_as_text() -> None:
    with figtrace.recording() as rec:
        a = values.text("inr", Decimal("4620000"))
        b = values.text("inr", Decimal("4618000"))
    assert a == b  # both '₹46.2 L'
    assert figtrace.tokenise({"t": f"It came in at {a}"}, rec) is None


def test_nothing_is_recorded_outside_a_recording_or_while_filling() -> None:
    assert values.text("days", 44) == "44 d"
    with figtrace.recording() as rec:
        t = values.text("days", 44)
        got = figtrace.tokenise({"t": f"DSO {t}"}, rec)
        assert got is not None
        before = dict(rec.seen)
        figtrace.fill(got["at"][0][1], got["figs"])
        assert rec.seen == before


def test_an_inner_recording_is_seen_by_the_outer() -> None:
    with figtrace.recording() as outer, figtrace.recording():
        values.text("days", 44)
    assert "44 d" in outer.seen


def test_a_bare_count_is_never_a_token() -> None:
    with figtrace.recording() as rec:
        n = values.text("count", 5)
    assert figtrace.tokenise({"t": f"{n} items in FY25"}, rec) is None


def test_one_figure_spelt_two_ways_is_one_call() -> None:
    """Figure style 15 (owner, 7 Dec 2026): the macOS CI fail of PR #331. A chart read the figure
    as a float ('11200607.36341'), the words from the stored results ('11200607.363410'): two
    calls wrote '₹0.94 Cr', so it stayed text on one platform only. The recorder keeps a float or
    a Decimal at the six places a night stores a result in, so both are one call."""
    from othor.briefs import values
    from othor.core import figtrace

    with values.figure_style(None), figtrace.recording() as rec:
        a = values.text("inr", 11200607.36341)
        b = values.text("inr", Decimal("11200607.363410"))
    assert a == b
    assert rec.seen[a]["kind"] != "?"
    assert rec.seen[a]["args"] == ["inr", {"d": "11200607.36341"}]


def test_a_run_sealed_before_style_15_keeps_its_arguments_as_written() -> None:
    """Rule 2: a night sealed in figure style 14 replays its tokens byte for byte."""
    from othor.briefs import values
    from othor.core import figtrace

    with values.figure_style("14"), figtrace.recording() as rec:
        a = values.text("inr", 11200607.36341)
        values.text("inr", Decimal("11200607.363410"))
    assert rec.seen[a]["kind"] == "?"
    with values.figure_style("14"), figtrace.recording() as rec:
        values.text("inr", Decimal("11200607.363410"))
    assert rec.seen[a]["args"] == ["inr", {"d": "11200607.363410"}]
    with values.figure_style("14"), figtrace.recording() as rec:
        values.text("inr", 11200607.36341)
    assert rec.seen[a]["args"] == ["inr", {"d": "11200607.36341"}]
