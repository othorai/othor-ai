# SPDX-License-Identifier: Apache-2.0
"""0.43.2, from the 1 Dec live check: the answer loop never runs one tool four times; the
evidence is the card the verdict's figures came from; Big Picture is linked, never pasted; a
card is never shown twice in one conversation; a question for phone numbers or for how to add
someone to a brief gets a short plain reply with a link, by code, with or without a model; the
kicker and the chips' quiet lines are code's; "with a down ₹3.51 L" reads plainly."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from othor.chat import chips
from othor.chat import short as S
from othor.chat import tools_registry as reg
from othor.chat import turn as T
from othor.tools import Card, Refused
from tests.unit.chat.test_turn import WHY, Recorded, step

ACTIVE = Card(
    "breakdown",
    "Active customers by region · Oct 2026",
    facts=[("Active customers · Oct 2026", "115"), ("Largest region", "West · 52")],
    table={
        "columns": ["Region", "Active customers", "Share"],
        "lines": [["West", "52", "45%"], ["South", "40", "35%"]],
        "total": ["Total", "115", ""],
    },
    provenance={"name": "Active customers", "run": 2, "run_date": "2026-11-01"},
)
BIG = Card(
    "big_picture",
    "This morning's Big Picture",
    facts=[("Net revenue", "₹4.62 Cr")],
    lines=["South fell in October; West's rise hid it.", "Look first: the 15 quiet customers."],
)
NAMES = {"why_changed", "breakdown", "big_picture", "findings", "definition", "metric"}


@pytest.fixture
def ctx(monkeypatch):
    calls: list[tuple[str, dict[str, Any]]] = []
    cards = {"why_changed": WHY, "breakdown": ACTIVE, "big_picture": BIG}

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
        T, "pack", lambda c: {"numbers": [{"key": "net_revenue", "name": "Net revenue"}]}
    )
    monkeypatch.setattr(S, "finding_for", lambda c, text: None)
    monkeypatch.setattr(S, "brief_path", lambda c: "/brief?panel=share&b=b1")
    c = SimpleNamespace(company=SimpleNamespace(id=1), today=None, s=None, settings=None)
    return SimpleNamespace(ctx=c, calls=calls)


def test_the_same_tool_twice_is_not_run_again_and_the_turn_answers(ctx) -> None:
    same = step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}')
    gw = Recorded(dict(same), dict(same), dict(same), dict(same), dict(same))
    t = T.run(ctx.ctx, gw, "Overdue in the key segment stepped up: should I worry?", actor="u")
    assert ctx.calls == [("why_changed", {"metric": "net_revenue"})]  # run once
    assert len(gw.sent) <= 3  # told once, then answered from what it has
    assert any("already have this result" in str(x.get("steps")) for x in gw.sent[1:])
    assert t.shape == "answer" and t.cards


class _Picks(Recorded):
    """Answers with the slot of "Largest fall" once both tools ran (as a model reads slots)."""

    def complete(self, company_id: Any, prompt: str, version: str, inputs: dict, **_k: Any):
        if not self.outs:
            fall = next(k for k, v in inputs["slots"].items() if v.startswith("Largest fall"))
            self.outs.append(step(step="answer", lead=f"South fell: {fall}.", next=[0]))
        return super().complete(company_id, prompt, version, inputs)


def test_the_evidence_is_the_card_the_verdict_used(ctx) -> None:
    """South's ₹ fall must not be evidenced by an active-customers table (fix h)."""
    gw = _Picks(
        step(
            step="tool",
            tool="breakdown",
            args_json='{"metric": "active_customers", "by": "region"}',
        ),
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
    )
    t = T.run(ctx.ctx, gw, "What happened in South?", actor="u")
    p = t.proposal()
    assert t.lead == "South fell: South · down ₹1.4 Cr."
    assert p["cards"][p["evidence"]]["tool"] == "why_changed"
    assert p["kicker"] == "Net revenue · Oct 2026"


def test_big_picture_is_linked_never_pasted(ctx) -> None:
    gw = Recorded(
        step(step="tool", tool="big_picture"),
        step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
        step(step="answer", lead="Start with South.", next=[]),
    )
    t = T.run(ctx.ctx, gw, "What should I look at first today?", actor="u")
    p = t.proposal()
    assert all(c["tool"] != "big_picture" for c in p["cards"])
    assert {"text": "From this morning's Big Picture", "url": "/home?panel=big-picture"} in p[
        "links"
    ]


def test_a_card_already_shown_in_the_conversation_is_not_shown_again() -> None:
    p1 = T.Turn("answer", lead="a", cards=[WHY.as_json()]).proposal()
    p2 = T.Turn(
        "answer", lead="b", cards=[ACTIVE.as_json(), WHY.as_json(), WHY.as_json()]
    ).proposal()
    assert len(p2["cards"]) == 2  # one turn: once
    seen = T.signatures([p1])
    out = T.drop_seen(p2, seen)
    assert [c["tool"] for c in out["cards"]] == ["breakdown"]


def test_an_empty_card_is_not_shown_beside_one_with_figures() -> None:
    empty = Card("metric", "revenue", empty="There's no finished run yet.").as_json()
    bare = Card("metric", "Export revenue").as_json()
    p = T.Turn("answer", lead="a", cards=[empty, bare, WHY.as_json()]).proposal()
    assert [c["tool"] for c in p["cards"]] == ["why_changed"]


@pytest.mark.parametrize("model", [True, False])
def test_phone_numbers_get_a_short_reply_with_the_finding(ctx, monkeypatch, model) -> None:
    monkeypatch.setattr(
        S,
        "finding_for",
        lambda c, text: {
            "title": "15 customers still marked active haven't invoiced in 90+ days",
            "url": "/sweep/finding/fp1?run=39",
        },
    )
    gw = Recorded() if model else None
    t = T.run(ctx.ctx, gw, "Give me the phone numbers of the 15 quiet customers", actor="u")
    p = t.proposal()
    assert p["short"] is True and t.shape == "cant" and not p["cards"]
    assert t.lead.startswith("I can't see phone numbers here.")
    assert {"text": "See the 15 in Sweep", "url": "/sweep/finding/fp1?run=39"} in p["links"]
    low = t.lead.lower()
    for rule in ("not allowed", "personal", "computed by code", "run #", "privacy"):
        assert rule not in low
    assert ctx.calls == [] and (gw is None or gw.sent == [])


def test_how_to_add_someone_to_a_brief(ctx) -> None:
    t = T.run(ctx.ctx, None, "How do I add someone to a brief?", actor="u")
    p = t.proposal()
    assert p["short"] is True
    assert "**Morning Brief**" in t.lead and "**Recipients**" in t.lead
    assert p["links"] == [
        {"text": "Go to Morning Brief › Recipients", "url": "/brief?panel=share&b=b1"}
    ]


def test_plain_grammar_after_the_slots_are_filled() -> None:
    assert T.tidy("Overdue stood at ₹97 L, with a down ₹3.51 L on the week before.") == (
        "Overdue stood at ₹97 L, with a fall of ₹3.51 L on the week before."
    )
    assert T.tidy("an up ₹2 Cr") == "a rise of ₹2 Cr"
    assert T.tidy("31–60 days's share grew") == "31–60 days' share grew"


def test_chips_carry_a_quiet_line() -> None:
    c = chips.ask("What happened in South?", "why_changed", line="Region by region")
    assert c["line"] == "Region by region" and chips.valid(c, {"why_changed"})
    assert "line" not in chips.open_("Open", "/sweep")


def test_a_here_chip_is_a_step_in_place() -> None:
    """0.47: a `here` chip posts by htmx under the answer (no page change); its address must be
    an app page as an `open` chip's is."""
    from othor.web.chat_cards_view import next_rows
    from othor.web.templating import templates

    ok = chips.here("Do it here", "/sweep/x?y=1")
    assert chips.valid(ok, set())
    assert not chips.valid(chips.here("Elsewhere", "https://example.com/x"), set())
    assert not chips.valid(chips.here("Elsewhere", "//example.com/x"), set())
    rows = next_rows([ok])
    assert rows == [
        {"kind": "here", "k": "Do", "text": "Do it here", "line": "", "url": "/sweep/x?y=1"}
    ]
    html = templates.env.from_string(
        '{% from "components/ask_answer.html" import next_steps %}'
        '{{ next_steps("N", rows, {}, "") }}'
    ).render(rows=rows)
    assert '<button class="ans-pill is-go" type="button" hx-post="/sweep/x?y=1"' in html
    assert '<div class="ans-here" aria-live="polite"></div>' in html


def test_a_sentence_reading_the_rest_as_one_customer_is_dropped() -> None:
    """#275 (0.47): the owner's 3 Dec answer said the biggest slice "sits under a customer simply
    named "Other""; such a sentence goes, the rest stays."""
    said = (
        "Net revenue was {n1} in November. The biggest slice sits under a customer simply named "
        '"Other" rather than a real buyer. All other customers together carry {n2}.'
    )
    kept, n = T.drop_rest_as_one(said)
    assert n == 1 and 'Other"' not in kept
    assert kept == "Net revenue was {n1} in November. All other customers together carry {n2}."
    assert T.drop_rest_as_one("Ravira Exports leads; the others follow.") == (
        "Ravira Exports leads; the others follow.",
        0,
    )
