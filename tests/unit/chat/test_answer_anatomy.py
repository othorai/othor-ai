# SPDX-License-Identifier: Apache-2.0
"""The answer in the side panel (0.43.3, owner 1 Dec 2026): a stored turn as kicker, verdict,
reason, ONE piece of evidence, links, draft, What to do next and the foot. Nothing recomputed:
every figure is the stored card's; no card shows twice in a conversation; a report the turn read
is linked, never pasted; a stored raw comparison reads as its words."""

from __future__ import annotations

from othor.web import chat_cards_view as v


def _card(**kw):
    base = {"tool": "why_changed", "title": "Why Net revenue moved · Oct 2026", "facts": []}
    return {**base, **kw}


SOUTH = _card(
    facts=[["Largest fall", "South · down ₹1.35 Cr"], ["Largest gain", "West · up ₹1.10 Cr"]],
    provenance={"name": "Net revenue", "run": 31, "run_date": "2026-11-30", "version": 4},
)
ACTIVE = _card(
    tool="breakdown",
    title="Active customers by region · Oct 2026",
    table={"columns": ["Region", "Active customers", "Share"], "lines": [["South", "40", "35%"]]},
)


def test_verdict_is_the_first_sentence_and_the_rest_is_the_reason() -> None:
    a = v.answer(
        {
            "kind": "turn",
            "shape": "answer",
            "lead": "South fell **₹1.35 Cr** in October. West's rise hid it.",
            "story": "Worth a word with the South team.",
            "cards": [SOUTH],
        }
    )
    assert a["verdict"] == "South fell **₹1.35 Cr** in October."
    assert a["reason"] == "West's rise hid it.\n\nWorth a word with the South team."
    assert a["kicker"] == "Net revenue · Oct 2026"


def test_the_evidence_is_the_card_the_verdict_uses_and_only_one() -> None:
    p = {"kind": "turn", "shape": "answer", "lead": "x.", "cards": [ACTIVE, SOUTH], "evidence": 1}
    a = v.answer(p)
    assert a["evidence"]["kind"] == "figures"
    f = a["evidence"]["figures"][0]
    assert (f["label"], f["value"], f["unit"], f["note"]) == (
        "Largest fall",
        "−₹1.35",
        "Cr",
        "South",
    )


def test_a_card_is_never_shown_twice_in_a_conversation() -> None:
    seen: set[str] = set()
    p = {"kind": "turn", "shape": "answer", "lead": "One. Two. Three.", "cards": [SOUTH]}
    assert v.answer(p, seen=seen)["evidence"] is not None
    assert v.answer(p, seen=seen)["evidence"] is None


def test_the_big_picture_is_linked_never_pasted() -> None:
    bp = {"tool": "big_picture", "title": "Big Picture", "lines": ["a", "b", "c"]}
    a = v.answer({"kind": "turn", "shape": "answer", "lead": "x. y. z.", "cards": [bp, SOUTH]})
    assert a["links"] == [v.BIG_PICTURE] and a["evidence"]["head"].startswith("Why Net")


def test_a_raw_comparison_reads_as_words_and_one_month_is_singular() -> None:
    c = _card(
        tool="metric",
        title="Net revenue",
        facts=[
            ["Net revenue", "₹4.77 Cr"],
            ["Compared", "{'kind': 'history', 'text': '1 months of history'}"],
            ["A", "1"],
            ["B", "2"],
        ],
    )
    a = v.answer({"kind": "turn", "shape": "answer", "lead": "x. y. z.", "cards": [c]})
    cells = [r["cells"][0] for r in a["evidence"]["rows"]]
    assert "1 month of history" in cells and not any("{" in x for x in cells)


def test_an_empty_or_bare_card_is_not_evidence_and_a_short_reply_is_plain() -> None:
    empty = {"tool": "metric", "title": "revenue", "empty": "There's no finished run yet."}
    bare = {"tool": "metric", "title": "Export revenue", "facts": []}
    a = v.answer(
        {
            "kind": "turn",
            "shape": "cant",
            "lead": "I can't see phone numbers here.",
            "cards": [empty, bare],
            "links": [{"text": "See the 15 in Sweep", "url": "/sweep/finding/abc?run=3"}],
            "short": True,
        }
    )
    assert a["short"] and a["evidence"] is None and a["next"] == []
    assert a["links"] == [{"text": "See the 15 in Sweep", "url": "/sweep/finding/abc?run=3"}]


def test_links_go_to_the_apps_own_pages_only() -> None:
    a = v.answer(
        {
            "kind": "turn",
            "shape": "cant",
            "lead": "x.",
            "links": [
                {"text": "Out", "url": "https://example.com"},
                {"text": "In", "url": "/brief"},
            ],
        }
    )
    assert a["links"] == [{"text": "In", "url": "/brief"}]


def test_next_rows_say_go_to_or_ask_next_with_a_quiet_line() -> None:
    rows = v.next_rows(
        [
            {"kind": "open", "text": "Open the finding", "url": "/sweep/finding/x?run=1"},
            {"kind": "ask", "text": "How is Net revenue worked out?", "tool": "definition"},
            {"kind": "open", "text": "Away", "url": "//evil.example"},
        ]
    )
    assert [(r["k"], r["line"]) for r in rows] == [
        ("Go to", "The finding in Sweep"),
        ("Ask next", "What it counts and where it comes from"),
    ]


def test_provenance_never_says_run_hash() -> None:
    w = v.provenance(SOUTH)
    assert "#" not in w["head"] and all("#" not in val for _, val in w["lines"])
    assert "night of 30 Nov 2026" in w["head"]
