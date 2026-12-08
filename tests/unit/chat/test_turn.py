# SPDX-License-Identifier: Apache-2.0
"""Chat 2.0 (0.43, M43.5): the guided-answer loop, on recorded model outputs (no model is ever
called). The loop calls tools through the registry, at most four steps; every figure in the
words comes from a slot filled by code, a sentence with a bare figure or a contradicting
direction is dropped; a reply that fits no shape is retried once, then code's words show with
the cards; one clarifying question, never two in a row; the not-available-yet card is code's."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from othor.chat import chips
from othor.chat import tools_registry as reg
from othor.chat import turn as T
from othor.tools import Card, Refused

WHY = Card(
    "why_changed",
    "Why Net revenue moved · Oct 2026",
    facts=[
        ("Net revenue · Oct 2026", "₹4.62 Cr"),
        ("Change on Sep 2026", "down ₹19 L"),
        ("Largest fall", "South · down ₹1.4 Cr"),
        ("Largest gain", "West · up ₹1.21 Cr"),
    ],
    table={
        "columns": ["Region", "Sep 2026", "Oct 2026", "Change"],
        "lines": [
            ["South", "₹2.83 Cr", "₹1.43 Cr", "−₹1.4 Cr"],
            ["West", "₹70.3 L", "₹1.91 Cr", "+₹1.21 Cr"],
        ],
        "total": ["Total", "₹4.81 Cr", "₹4.62 Cr", "−₹19 L"],
    },
    chips=[
        chips.ask("Is South's drop a one-off?", "findings"),
        chips.open_("Open the finding", "/sweep/finding/abc?run=2"),
        chips.ask("How is Net revenue worked out?", "definition"),
        chips.open_("Somewhere else", "https://evil.example/"),  # never shown
    ],
    focus={"metric": "net_revenue", "period": "2026-10-01", "by": "region"},
    provenance={"name": "Net revenue", "run": 2, "run_date": "2026-11-01", "version": 2},
    data={
        "metric": "net_revenue",
        "largest_fall": {"part": "South"},
        "largest_gain": {"part": "West"},
    },
)
NAMES = {"why_changed", "breakdown", "compare", "definition", "goal_status", "findings", "metric"}


@dataclass
class _Got:
    output: dict[str, Any] | None
    ok: bool = True
    guard: str = "passed"


class Recorded:
    """The gateway with recorded outputs, one per call; records what each call was sent."""

    def __init__(self, *outs: dict[str, Any] | None) -> None:
        self.outs = list(outs)
        self.sent: list[dict[str, Any]] = []

    def has_model(self, company_id: Any, prompt_id: str) -> bool:
        return True

    def complete(self, company_id: Any, prompt: str, version: str, inputs: dict, **_k: Any) -> _Got:
        assert (prompt, version) == T.TURN
        self.sent.append(inputs)
        out = self.outs.pop(0) if self.outs else None
        return _Got(out) if out is not None else _Got(None, ok=False, guard="unavailable")


def step(**kw: Any) -> dict[str, Any]:
    base = {
        "step": "",
        "tool": "",
        "args_json": "{}",
        "lead": "",
        "story": "",
        "question": "",
        "choices": [],
        "missing": "",
        "next": [],
    }
    return {**base, **kw}


@pytest.fixture
def ctx(monkeypatch):
    calls: list[tuple[str, dict[str, Any]]] = []
    cards = {"why_changed": WHY}

    def call(c: Any, name: str, args: Any, *, actor: str, role: str = "admin") -> Card:
        calls.append((name, dict(args)))
        if name not in cards:
            raise Refused(f"there's no tool called {name}")
        return cards[name]

    monkeypatch.setattr(reg, "call", call)
    monkeypatch.setattr(reg, "names", lambda: set(NAMES))
    monkeypatch.setattr(
        reg, "listing", lambda: [{"name": n, "kind": "read"} for n in sorted(NAMES)]
    )
    monkeypatch.setattr(
        T,
        "pack",
        lambda c: {
            "numbers": [
                {"key": "net_revenue", "name": "Net revenue"},
                {"key": "line_revenue", "name": "Invoiced line value"},
                {"key": "export_invoiced", "name": "Export invoiced value"},
            ]
        },
    )
    c = SimpleNamespace(company=SimpleNamespace(id=1), today=None, s=None, settings=None)
    return SimpleNamespace(ctx=c, calls=calls, cards=cards)


def test_a_tool_step_then_a_slotted_answer(ctx) -> None:
    gw = Recorded(
        step(step="tool", tool="why_changed", args_json='{"metric": "Net revenue"}'),
        step(
            step="answer",
            lead="Net revenue was **{n1}** in October. South fell {n3}.",
            story="",
            next=[1, 0],
        ),
    )
    t = T.run(ctx.ctx, gw, "Why did net revenue fall?", actor="u")
    assert t.shape == "answer" and t.worded
    assert t.lead == "Net revenue was **₹4.62 Cr** in October. South fell South · down ₹1.4 Cr."
    assert ctx.calls == [("why_changed", {"metric": "Net revenue"})]
    assert [c["text"] for c in t.chips] == [
        "Open the finding",
        "Is South's drop a one-off?",
        "How is Net revenue worked out?",
    ]
    assert all(c.get("url", "/").startswith("/") for c in t.chips)  # the outside link never shows
    assert t.cards[0]["table"]["total"][2] == "₹4.62 Cr" and t.focus["by"] == "region"
    # the model saw labelled slots, never a bare figure in the card
    second = gw.sent[1]
    assert second["slots"]["{n1}"] == "Net revenue · Oct 2026: ₹4.62 Cr"
    assert not re.search(r"\d", re.sub(r"\{n\d+\}", "", str(second["steps"])))


def test_a_bare_figure_or_a_wrong_direction_drops_its_sentence(ctx) -> None:
    gw = Recorded(
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(
            step="answer",
            lead="Net revenue was {n1}. It fell by 19 lakh.",
            story="Net revenue rose in October. South grew strongly. West grew.",
        ),
    )
    t = T.run(ctx.ctx, gw, "How did October go?", actor="u")
    assert t.lead == "Net revenue was ₹4.62 Cr." and t.story == "West grew."


def test_every_sentence_dropped_gives_codes_first_line(ctx) -> None:
    gw = Recorded(
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(step="answer", lead="Revenue fell by 4.2 crore."),
    )
    t = T.run(ctx.ctx, gw, "Why?", actor="u")
    assert t.shape == "answer" and not t.worded
    assert t.lead.startswith("Net revenue · Oct 2026: ₹4.62 Cr, down ₹19 L on Sep 2026.")
    assert "Largest fall: South · down ₹1.4 Cr" in t.lead


def test_at_most_four_tool_steps_then_it_must_answer(ctx) -> None:
    def tool(n: int) -> dict[str, Any]:  # each a different period (the same call isn't re-run)
        return step(
            step="tool",
            tool="why_changed",
            args_json=json.dumps({"metric": "net_revenue", "period": f"2026-0{n}"}),
        )

    gw = Recorded(*(tool(n) for n in range(1, 8)))
    t = T.run(ctx.ctx, gw, "Why?", actor="u")
    assert len(ctx.calls) == T.MAX_STEPS == 4
    assert gw.sent[4]["steps_left"] == 0 and "rejected" in gw.sent[5]
    assert t.shape == "answer" and not t.worded  # code's words over the cards it has
    assert len(t.trace) == 4


def test_an_answer_without_a_card_is_retried_then_falls_back_with_a_step(ctx) -> None:
    gw = Recorded(step(step="answer", lead="All good."), step(step="answer", lead="Still good."))
    t = T.run(ctx.ctx, gw, "How are we?", actor="u")
    assert "rejected" in gw.sent[1]
    assert t.shape == "cant" and t.lead == T.NOTHING and t.chips and not t.cards
    assert "can only be left for now" not in t.lead


def test_a_refused_tool_is_reported_back_and_the_loop_goes_on(ctx) -> None:
    gw = Recorded(
        step(step="tool", tool="nope", args_json="{}"),
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(step="answer", lead="Net revenue was {n1}."),
    )
    t = T.run(ctx.ctx, gw, "Why?", actor="u")
    assert gw.sent[1]["steps"][0] == {"tool": "nope", "refused": "there's no tool called nope"}
    assert t.lead == "Net revenue was ₹4.62 Cr." and t.trace[0]["refused"]


def test_one_clarifying_question_with_choices_from_the_business_model(ctx) -> None:
    gw = Recorded(
        step(
            step="clarify",
            question="Which revenue do you mean?",
            choices=["net_revenue", "line_revenue", "made_up"],
        )
    )
    t = T.run(ctx.ctx, gw, "Show me revenue", actor="u")
    assert t.shape == "clarify" and t.lead == "Which revenue do you mean?"
    assert [c["text"] for c in t.chips] == ["Net revenue", "Invoiced line value"]
    assert t.focus == {"pending": "Show me revenue"}


def test_never_two_questions_in_a_row(ctx) -> None:
    gw = Recorded(
        step(step="clarify", question="Which one?", choices=["net_revenue", "line_revenue"]),
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(step="answer", lead="Net revenue was {n1}."),
    )
    t = T.run(
        ctx.ctx,
        gw,
        "Net revenue",
        actor="u",
        last_shape="clarify",
        focus={"pending": "Show me revenue"},
    )
    assert gw.sent[0]["no_clarify"] is True and "rejected" in gw.sent[1]
    assert t.shape == "answer"


def test_a_word_that_fits_several_numbers_is_asked_by_code(ctx) -> None:
    ctx.cards["why_changed"] = Card(
        "why_changed",
        "Numbers that match “revenue”",
        data={
            "ambiguous": [
                {"key": "net_revenue", "name": "Net revenue"},
                {"key": "line_revenue", "name": "Invoiced line value"},
            ]
        },
    )
    gw = Recorded(step(step="tool", tool="why_changed", args_json='{"metric": "revenue"}'))
    t = T.run(ctx.ctx, gw, "Why is revenue down?", actor="u")
    assert t.shape == "clarify" and len(gw.sent) == 1
    assert [c["text"] for c in t.chips] == ["Net revenue", "Invoiced line value"]


def test_the_not_available_yet_reply_is_codes(ctx) -> None:
    draft = reg.Draft(
        "add_breakdown",
        "Change to Net revenue",
        rows=[("Broken down by", "region", "region, product family")],
        lead="I can add product family to Net revenue so it's worked out every night from now on:",
        changes=[{"op": "put", "type": "metric", "key": "net_revenue", "body": {}}],
    ).as_json()
    other = Card(
        "breakdown",
        "Invoiced line value by product family · Jul–Sep 2026",
        table={
            "columns": ["Product family", "Invoiced line value", "Share"],
            "lines": [["Cotton", "₹4.91 Cr", "34%"]],
            "total": None,
        },
    )
    ctx.cards["breakdown"] = Card(
        "breakdown",
        "Net revenue by region · Jul–Sep 2026",
        table={
            "columns": ["Region", "Net revenue", "Share"],
            "lines": [["South", "₹8.09 Cr", "58%"]],
            "total": ["Total", "₹14 Cr", ""],
        },
        chips=[chips.ask("Net revenue by customer", "breakdown")],
        draft=draft,
        data={
            "not_yet": {
                "name": "Net revenue",
                "want": "Product family",
                "span": "Jul–Sep 2026",
                "why": "“Product family” is a breakdown of Invoiced line value.",
                "more": [other.as_json()],
            }
        },
    )
    gw = Recorded(
        step(
            step="tool",
            tool="breakdown",
            args_json='{"metric": "net_revenue", "by": "product family"}',
        )
    )
    t = T.run(ctx.ctx, gw, "Revenue by product category for Q3", actor="u")
    assert len(gw.sent) == 1 and t.shape == "not_yet" and not t.worded
    # 0.43.2: the card's own lead (the totals first), the one card: never the padding beside it
    assert t.lead == "I don't have Net revenue by product family yet."
    assert (
        len(t.cards) == 1 and t.draft == draft and t.not_yet["why"].startswith("“Product family”")
    )
    assert "Run again" not in str(t.proposal()) and "Refresh everything" not in str(t.proposal())


def test_a_change_request_goes_to_the_business_model_chat(ctx) -> None:
    t = T.run(ctx.ctx, Recorded(step(step="change")), "Kochi invoices from December", actor="u")
    assert t.shape == "change" and not ctx.calls


def test_the_model_down_before_any_step_routes_by_code(ctx, monkeypatch) -> None:
    seen = {}

    def fake_no_model(c, q, *, actor, focus, last_shape="", progress=None, page_tool=""):
        seen["q"] = q
        return T.Turn("answer", lead="code")

    monkeypatch.setattr(T, "no_model", fake_no_model)
    t = T.run(ctx.ctx, Recorded(None), "Why did net revenue fall?", actor="u")
    assert seen["q"] == "Why did net revenue fall?" and t.guard == "template:unavailable"


def test_a_cant_needs_a_sentence_and_a_step(ctx) -> None:
    gw = Recorded(
        step(step="cant", missing="Your competitors' prices aren't in any of your sources.")
    )
    t = T.run(ctx.ctx, gw, "What do my competitors charge?", actor="u")
    assert t.shape == "cant" and t.chips and t.lead.startswith("Your competitors' prices")


def test_whole_cuts_at_the_last_full_sentence() -> None:
    text = "One sentence here. Two sentences here. Three sentences that run long."
    assert T.whole(text, 40) == "One sentence here. Two sentences here."
    assert T.whole("Short.", 40) == "Short."


def test_no_slicing_of_model_text_in_the_loop() -> None:
    """Plan 6: no `[:N]` on model output in the turn (a guard against cut-off replies)."""
    src = Path(T.__file__).read_text()
    assert not re.search(r"\.get\(\"(lead|story|missing|question)\"[^\n]*\)\)?\[:", src)
    assert not re.search(r"(lead|story|missing)\s*\[:\s*\d", src)


def test_chips_are_valid_by_construction() -> None:
    names = {"why_changed"}
    assert chips.valid(chips.ask("Why?", "why_changed"), names)
    assert not chips.valid(chips.ask("Why?", "nope"), names)
    assert chips.valid(chips.open_("Open", "/sweep/finding/x?run=2"), names)
    for bad in ("https://x.example/", "//x.example/a", "/admin", "javascript:alert(1)"):
        assert not chips.valid(chips.open_("Open", bad), names), bad
    many = [chips.ask(f"Q{i}", "why_changed") for i in range(6)]
    assert len(chips.pick(many + many, names)) == 3


def test_progress_lines_come_in_the_order_the_work_does(ctx) -> None:
    """#266 (0.45): "Putting it into words…" showed before "Looking at why … moved…": it was
    said after every tool step, though the model may look again. Words come last, once."""
    gw = Recorded(
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(
            step="tool",
            tool="why_changed",
            args_json='{"metric": "net_revenue", "period": "2026-09"}',
        ),
        step(step="answer", lead="Net revenue was **{n1}** in October."),
    )
    said: list[str] = []
    T.run(ctx.ctx, gw, "Why did net revenue fall?", actor="u", progress=lambda a, b: said.append(a))
    assert said[0] == T.READING[0] and said[-1] == T.WORDING[0]
    assert said.count(T.WORDING[0]) == 1
    looks = [i for i, x in enumerate(said) if x.startswith("Looking at why")]
    assert len(looks) == 2 and all(i < said.index(T.WORDING[0]) for i in looks)


def test_a_follow_up_keeps_the_period_it_follows(ctx) -> None:
    """#267 (0.45): after an answer about the week of 19 Oct, the model's "2026-10" is that week,
    not the week holding 1 Oct; a month that doesn't hold it, or a full date, is left as named."""
    gw = Recorded(
        step(
            step="tool",
            tool="why_changed",
            args_json='{"metric": "net_revenue", "period": "2026-10"}',
        ),
        step(step="answer", lead="Net revenue was **{n1}**."),
    )
    T.run(
        ctx.ctx,
        gw,
        "Compare with last year",
        actor="u",
        focus={"metric": "net_revenue", "period": "2026-10-19"},
    )
    assert ctx.calls == [("why_changed", {"metric": "net_revenue", "period": "2026-10-19"})]
    assert T.keep_period({"a": "2026-09"}, {"period": "2026-10-19"}) == {"a": "2026-09"}
    assert T.keep_period({"a": "2026-10-05"}, {"period": "2026-10-19"}) == {"a": "2026-10-05"}
