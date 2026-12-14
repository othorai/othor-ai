# SPDX-License-Identifier: Apache-2.0
"""One word, many ways to say it (the ⋯ menu's PDF): every preset word comes from the code's own
lists when the PDF is made, so a new status word, direction word, unit or check can't be left out;
every Kept and Left out is the real checks' answer; the everyday variants are read honestly."""

from __future__ import annotations

import datetime as dt

from othor.ai import guards
from othor.bm_document import build as bm_build
from othor.bm_document import words
from othor.briefs import values
from othor.core import figtrace, meaning
from othor.engine import sweep_text
from tests.guards.test_plain_words import TERMS

DAY = dt.date(2026, 12, 6)


def _doc(currency: str = "INR", **kw):
    return words.content("Indigo Thread Co.", currency, DAY, **kw)


def _all(doc) -> str:
    return "\n".join(doc.texts())


def test_every_preset_word_is_in_the_document():
    text = _all(_doc())
    assert figtrace.WORDS, "values registers its words on import"
    for key, said in figtrace.WORDS.items():
        assert said in text, key
    for phrase in words.expand_all(meaning.STATUS) + words.expand_all(meaning.DIRECTION):
        assert phrase in text, phrase
    # every way of writing a status word the code reads as that word
    for p in meaning.STATUS:
        for w in words.expand_raw(p):
            assert w in text, w
    # the other ways of writing a status (#318) and every word the direction check reads
    for _p, word in meaning.VARIANTS:
        for w in words.variant_ways(word) if word else []:
            assert w in text, w
    for way in ("up", "down"):
        for w in words.guard_words(way):
            assert w in text, w


def test_every_word_says_when_it_is_worked_out():
    # a new word in values.WORDS or meaning.STATUS without its "when" fails here
    assert set(figtrace.WORDS) <= set(words.WHEN), set(figtrace.WORDS) - set(words.WHEN)
    status = set(words.expand_all(meaning.STATUS))
    assert status <= set(words.STATUS_WHEN), status - set(words.STATUS_WHEN)
    assert status <= set(words.CONTRARY), status - set(words.CONTRARY)


def test_each_status_card_keeps_the_word_and_leaves_out_a_change_and_a_drop():
    part = next(p for p in _doc().parts if p.title == "Status words")
    for card in part.cards[:-1]:  # the last is "unchanged", checked by direction
        verdicts = [e.verdict for e in card.examples if e.label == "Othor AI writes"]
        assert verdicts[0] == "Kept", card.word
        assert verdicts[-2].startswith("Left out") and "status" in verdicts[-2], card.word
        assert verdicts[-1].startswith("Left out"), card.word
    steady = part.cards[-1]
    assert [e.verdict for e in steady.examples[1:]] == [
        "Kept",
        "Kept",
        "Left out: it says the number stayed the same when it moved",
    ]


def test_the_verdicts_are_the_real_checks():
    fact = "Orders · 1,240 this week · within its usual range"
    assert words.check_status(fact, "Orders came in at 1,240, within the usual range.")[1] == []
    assert (
        "meaning-word"
        in words.check_status(fact, "Orders came in at 1,240, above its usual range.")[1]
    )
    assert (
        "digit" in words.check_status(fact, "Orders came in at 1,250, within its usual range.")[1]
    )
    assert words.check_move("Orders fell.", 1, "Orders") == ["direction"]
    rows = {r[0]: r for r in words.direction_rows()}
    assert rows["rose"][1:] == ("Up", "Kept", "Left out: it says the number moved the other way")
    assert rows["fell"][1:] == ("Down", "Left out: it says the number moved the other way", "Kept")


def test_variants_are_read_by_the_checks_and_the_gaps_listed():
    part = next(p for p in _doc().parts if p.number == "5")
    rows = part.tables[0].rows
    assert len(rows) == len(words.VARIANTS)
    got = {r[0].strip("“”"): r[1] for r in rows}
    assert got["higher than usual"] == "A move up"
    assert (
        got["within the normal range"] == "Not recognised"
        or "usual" in got["within the normal range"]
    )
    assert got["held steady"] == "No change"
    assert got["₹1.4 Cr at risk"] == "Money at stake, not a status"
    # #318: every everyday wording of the first list is read as a status or a direction
    assert words.unrecognised() == []
    assert got["on schedule"] == "The same as “on track”" and got["plunged"] == "A move down"
    gaps = words.unrecognised()
    for g in gaps:  # honest: really not read as a status or a direction
        assert not meaning.words(g) and not guards._polarity(g)


def test_goal_wording_and_tags_come_from_the_code():
    text = _all(_doc(goal=("Net revenue", "inr", "567000000", "600000000", "risk", False)))
    assert values.goal_words("inr", 567000000, 600000000) in text
    assert "Net revenue · at today’s pace ₹56.7 Cr against the ₹60 Cr goal (yours)" in text
    from othor.engine.forecast.goals_v2 import OFF_TRACK, ON_TRACK

    assert f"{ON_TRACK}% likely or more" in text and f"{OFF_TRACK}% likely or less" in text


def test_every_unit_has_its_formats():
    doc = _doc()
    units = [r.unit for r in doc.formats]
    for unit in bm_build.UNIT_NAME:
        assert unit in units, unit
    text = _all(doc)
    for shown in ("₹4.62 Cr", "₹3.45 L", "2.9×", "38%", "45.3 days"):
        assert shown in text, shown
    assert "$" not in text  # an INR company sees rupees only


def test_a_dollar_company_sees_its_own_currency_and_rupees():
    text = _all(_doc("USD"))
    assert "$46.2M" in text and "₹4.62 Cr" in text


def test_every_check_by_its_plain_name():
    text = _all(_doc())
    for key in sweep_text.CATCHES:
        assert sweep_text.name_of(key) in text, key
        assert sweep_text.CATCHES[key] in text, key
    assert sweep_text.OUTSIDE_WORDS["label"] in text


def test_own_numbers_footer_and_file_name():
    doc = _doc(numbers=[("Net revenue", "inr", "46200000"), ("Return rate", "ratio", "0.0612")])
    text = _all(doc)
    assert "Your numbers, last night" in text and "6.1%" in text
    assert "Since 0.48 (4 December 2026)" in doc.note
    assert doc.footer.startswith("Indigo Thread Co. · One word, many ways to say it · 6 December")
    assert f"figure style {values.FIGURE_STYLE}" in doc.footer
    assert doc.file_name == "Indigo Thread Co. · Words Othor AI uses.pdf"


def test_plain_words():
    # what the app already shows for each check is quoted as it is (Sweep's own words)
    quoted = set(sweep_text.CATCHES.values())
    for t in _doc().texts():
        if t in quoted:
            continue
        assert not TERMS.search(t), t


def test_the_pdf():
    data = words.to_pdf(_doc())
    assert data.startswith(b"%PDF")
