# SPDX-License-Identifier: Apache-2.0
"""0.46 · Ask Othor AI, from the recorded Ask test of 3 Dec 2026, on the sample's 1 Nov night:
with no model, Othor AI's own "From last night" questions are answered from the finding they
name, never "Which one do you mean?" about a word in its title (#260); an average's "why it
moved" never reads as parts that add up: no contribution chart, and the card says so (#271)."""

from __future__ import annotations

from othor import tools
from othor.chat import suggest
from othor.chat import turn as T
from othor.core.tenancy import tenant_scope
from tests.web.test_ask_045 import _weekly_days
from tests.web.test_chat_turn import _ctx
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def test_othor_ais_own_questions_are_answered_without_a_model(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        worth = [q["text"] for q in suggest.worth_asking(s, ctx.today)]
        own = [q for q in worth if q.endswith(suggest.ENDINGS)]
        assert own, worth
        for q in own:
            t = T.no_model(ctx, q, actor="t", focus={})
            assert t.shape == "answer", (q, t.shape, t.lead)
            assert t.lead != "Which one do you mean?"
            (card,) = t.cards
            assert card["tool"] == "finding"
            assert card["data"]["fingerprint"] == suggest.asked_finding(s, ctx.today, q)
            # its own title (a source by the chat's name for it, #217)
            plain = card["title"].replace("PostgreSQL · ", "").replace("MySQL · ", "")
            assert plain == q.rsplit(":", 1)[0], (card["title"], q)
            assert any(c.get("kind") == "open" for c in t.chips)
        # the pill from the issue, word for word (a word in it fits several numbers)
        hit = next(q for q in own if q.startswith("14 customers still marked active"))
        assert suggest.asked_finding(s, ctx.today, hit) is not None
        # any other question is routed as before
        assert suggest.asked_finding(s, ctx.today, "Why did net revenue move?") is None
        s.rollback()


def test_an_averages_parts_never_read_as_adding_up(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        key, _name = _weekly_days(s, svc, cid)
        why = tools.call(_ctx(s, svc, cid), "why_changed", {"metric": key}, actor="t")
        net = tools.call(_ctx(s, svc, cid), "why_changed", {"metric": "net_revenue"}, actor="t")
        s.rollback()
    assert why.table is not None and why.chart is None
    assert why.table["total"][0] == "Overall"
    assert any("is an average, so each" in x and "doesn’t add up" in x for x in why.lines)
    assert why.data.get("parts_add") is False
    # a sum keeps its contribution chart and its Total
    assert net.chart is not None and net.table is not None and net.table["total"][0] == "Total"
    assert not any("doesn’t add up" in x for x in net.lines)
