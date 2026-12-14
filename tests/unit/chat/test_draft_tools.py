# SPDX-License-Identifier: Apache-2.0
"""The draft tools for the chat's answer loop (0.43): draft_goal, draft_join, answer_question.
Each returns a draft and writes nothing; Apply through tools_registry.apply_draft writes one
version; MCP never lists them."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from othor import tools
from othor.chat import questions
from othor.chat import tools_registry as reg
from othor.ontology import service
from othor.ontology.models import Question

TODAY = dt.date(2026, 11, 30)


def _ctx(staples, s):  # type: ignore[no-untyped-def]
    return tools.Ctx(s, None, staples.company(s), TODAY)


def test_draft_goal_monthly_beside_the_yearly_goal(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        n = service.current_number(s)
        card = reg.call(
            _ctx(staples, s),
            "draft_goal",
            {
                "metric": "net_revenue",
                "target": "5 Cr",
                "said": "Net revenue of at least ₹5 Cr every month",
                "period": "month",
            },
            actor="o",
        )
        d = card.draft
        assert d["state"] == "waiting" and service.current_number(s) == n  # nothing written
        assert d["rows"] == [
            ["Goal", "", "Net revenue at least ₹5 Cr each month to 31 Mar 2027"],
            ["Pace", "", "Same as the yearly ₹60 Cr goal, checked each month", "plain"],  # 0.43.3
        ]
        assert d["touches"][0].startswith("₹5 Cr each month is the same pace as your ₹60 Cr goal")
        assert d["why_line"].startswith("A monthly floor turns one year-end check into twelve")
        assert [c["key"] for c in d["changes"]] == ["net_revenue_each_month_by_2027_03_31"]
        v = reg.apply_draft(s, staples.company(s), d, actor="o")
        assert v is not None
        keys = {r.key for r in service.active(s, ["goal"])}
        assert {"net_revenue_by_2027_03_31", "net_revenue_each_month_by_2027_03_31"} <= keys


def test_draft_goal_monthly_at_another_pace_says_what_it_comes_to(staples) -> None:  # type: ignore[no-untyped-def]
    """0.43.2 (1 Dec live check): ₹4 Cr a month isn't the yearly goal's pace; the draft says
    what it comes to over the year beside the yearly goal, by code."""
    with staples.session() as s:
        d = reg.call(
            _ctx(staples, s),
            "draft_goal",
            {
                "metric": "net_revenue",
                "target": "4 Cr",
                "said": "net revenue at least ₹4 Cr every month",
                "period": "month",
            },
            actor="o",
        ).draft
        assert d["rows"][1] == [
            "Pace",
            "",
            "₹48 Cr a year at this pace, against the yearly ₹60 Cr goal",
            "plain",
        ]
        assert d["touches"][0] == (
            "₹4 Cr each month comes to ₹48 Cr over the year, against your yearly goal of "
            "₹60 Cr to 31 Mar 2027."
        )


def test_draft_goal_refuses_a_figure_the_owner_didnt_write(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s, pytest.raises(tools.Refused):
        reg.call(
            _ctx(staples, s),
            "draft_goal",
            {"metric": "net_revenue", "target": "75 Cr", "said": "grow net revenue"},
            actor="o",
        )


def test_draft_goal_replaces_only_the_named_goal(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        card = reg.call(
            _ctx(staples, s),
            "draft_goal",
            {"metric": "net_revenue", "target": "62 Cr", "said": "change the goal to ₹62 Cr"},
            actor="o",
        )
        (row,) = card.draft["rows"]
        assert "₹60 Cr" in row[1] and "₹62 Cr" in row[2]
        assert card.draft["lead"].startswith("I'd change ")


def test_draft_join_and_answer_question(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        card = reg.call(_ctx(staples, s), "draft_join", {"metric": "cogs_margin"}, actor="o")
        assert [c["type"] for c in card.draft["changes"]] == ["rule", "metric"]
        q = Question(
            text="Is there an approval limit on these?",
            why="",
            origin={},
            quick_replies=[],
            fingerprint=uuid.uuid4().hex,
            kind="needs",
            subject={"needs": "threshold", "suggestions": [], "decide": {}},
            rank_key="1|",
            unblocks={"needs": "threshold", "detectors": ["process_artefact"]},
        )
        s.add(q)
        s.flush()
        card = reg.call(
            _ctx(staples, s),
            "answer_question",
            {"said": "The approval limit is ₹2,00,000 on expenses"},
            actor="o",
        )
        assert card.draft["changes"][0]["body"]["limit"] == "200000"
        assert card.data["questions"] == [f"q:{q.id}"]
        v = reg.apply_draft(s, staples.company(s), card.draft, actor="o")
        assert (
            questions.close_answered(
                s, card.data["questions"], version=v.number, actor="o", now=dt.datetime.now(dt.UTC)
            )
            == 1
        )
        assert q.status == "answered"


def test_draft_tools_are_never_called_over_mcp(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s, pytest.raises(tools.Refused):
        tools.call(_ctx(staples, s), "draft_join", {"metric": "cogs_margin"}, actor="o", via="mcp")
    assert reg.lookup("draft_goal").kind == "draft"  # type: ignore[union-attr]
    assert reg.lookup("catalogue_search").kind == "read"  # type: ignore[union-attr]
