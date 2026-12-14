# SPDX-License-Identifier: Apache-2.0
"""0.43.3 (owner, 1 Dec 2026): "On this page" by intelligence on the sample's 1 Nov night. No
checkbox or chip: each question carries the page it was asked from (hidden), and code decides
whether it is about this page, another page (answered from it and linked "From <page> →") or
the whole of last night. No model is needed for it."""

from __future__ import annotations

import datetime as dt
import json
import uuid

import sqlalchemy as sa

from othor.ai.gateway import ProviderReply
from othor.chat import scope as S
from othor.core.tenancy import tenant_scope
from othor.setup.models import ChatMessage
from tests.web.test_chat_turn import _c
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

DAY = dt.date(2026, 11, 1)


def _pages(svc, cid):
    with svc.sf() as s, tenant_scope(cid):
        return S.pages(s, svc.settings, DAY), S.common_words(s)


def _last(svc, cid, c):
    with svc.sf() as s, tenant_scope(cid):
        m = s.scalars(
            sa.select(ChatMessage)
            .where(ChatMessage.thread_id == uuid.UUID(c), ChatMessage.role == "ai")
            .order_by(ChatMessage.created_at.desc())
        ).first()
        return dict(m.proposal or {})


def test_the_panel_has_no_on_this_page_checkbox_or_chip(night):  # noqa: F811
    env, h, *_ = night
    for path in ("/sweep", "/home", "/ontology", "/brief"):
        page = env.client.get(h + f"{path}?panel=othor&subject=ask").text
        assert "On this page" not in page, path
        assert 'type="checkbox" name="about"' not in page and "oc-focus" not in page, path
        assert f'<input type="hidden" name="page" value="{path}">' in page, path


def test_each_page_knows_what_it_shows(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    pages, common = _pages(svc, cid)
    by = {p.href: p for p in pages}
    assert by["/sweep"].items, "Sweep's finding titles"
    assert "Leadership" in by["/brief"].items  # the sample's brief
    assert "Net revenue" in common and "net" in common  # a number's name places nothing


def test_this_page_another_page_and_general_on_the_sample(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    pages, common = _pages(svc, cid)
    sweep = next(p for p in pages if p.href == "/sweep")
    title = sweep.items[0]
    # (a) a finding's title, asked on Sweep: this page, the item named
    got = S.classify(f"Tell me more about {title}", "/sweep", pages, common)
    assert (got.kind, got.page, got.item) == ("here", "Sweep", title)
    # the same words asked on Home: another page (where the finding lives), linked
    got = S.classify(f"Tell me more about {title}", "/home", pages, common)
    assert (got.kind, got.page) == ("other", "Sweep")
    assert got.link() == {"text": "From Sweep", "url": "/sweep"}
    # (b) a brief's name asked on Sweep: the Morning Brief
    got = S.classify("What does the Leadership brief say today?", "/sweep", pages, common)
    assert (got.kind, got.page, got.tool) == ("other", "Morning Brief", "brief")
    # (c) a number alone, anywhere: the whole of last night
    for path in ("/sweep", "/ontology", "/brief", "/home"):
        got = S.classify("Why did net revenue fall in October?", path, pages, common)
        assert got.kind == "general" and got.note == "", path


def test_another_page_is_answered_from_it_and_linked(night):  # noqa: F811
    """Without a model: asked on Home, "what did Sweep find?" reads Sweep's stored results and
    the answer carries "From Sweep →"; the event says the scope."""
    env, h, cid, _rid, svc = night
    r = _post(
        env,
        h,
        "/othor/reply",
        {
            "subject": "ask",
            "text": "Anything new in Sweep?",
            "back": "/home?panel=othor&subject=ask",
            "page": "/home",
        },
    )
    p = _last(svc, cid, _c(r))
    assert [x["tool"] for x in p["trace"]] == ["findings"]
    assert {"text": "From Sweep", "url": "/sweep"} in p["links"]
    page = env.client.get(h + f"/home?panel=othor&subject=ask&c={_c(r)}").text
    assert 'href="/sweep"' in page and "From Sweep" in page


def test_general_questions_ignore_the_page(night, monkeypatch):  # noqa: F811
    """With a model: a general question asked on Sweep reaches the loop without the page; a
    question about this page carries it."""
    from othor.web.routes import othor_chat as routes

    env, h, *_ = night
    seen: list[str] = []
    step = {"step": "answer", "lead": "Fine.", "story": "", "tool": "", "args_json": "{}"}
    step |= {"question": "", "choices": [], "missing": "", "next": []}

    class Fake:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):
            seen.append(json.dumps(messages))
            return ProviderReply(json.dumps(step), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Fake())
    back = "/sweep?panel=othor&subject=ask"
    _post(env, h, "/othor/reply", {"subject": "ask", "text": "How is cash?", "back": back})
    assert seen and "Asked on Sweep" not in seen[-1] and "About Sweep" not in seen[-1]
    _post(env, h, "/othor/reply", {"subject": "ask", "text": "Explain this one", "back": back})
    assert "Asked on Sweep" in seen[-1]


def test_a_findings_answer_sums_up_and_its_next_steps_follow_it(night):  # noqa: F811
    """0.43.3 review of "What did Sweep find last night?": the verdict sums the list up (not its
    first row), the kicker and the list's label differ, sources by name (no "in sales_dw"), and
    What to do next follows the answer, never the question asked."""
    env, h, cid, _rid, svc = night
    r = _post(
        env,
        h,
        "/othor/reply",
        {"subject": "ask", "text": "What did Sweep find last night?", "back": "/home"},
    )
    p = _last(svc, cid, _c(r))
    card = p["cards"][0]
    assert p["lead"].startswith("9 findings open after last night. All 9 are new. The largest: ")
    assert p["lead"] != card["lines"][0] and "(₹" in p["lead"]
    assert p["kicker"].lower() not in card["title"].lower()
    assert not any(" in sales_dw" in x or " in erp_db" in x for x in card["lines"])
    # Home review #6 (0.53): a source in plain words, never its key or a "PostgreSQL ·" tag
    assert any(" in the sales database " in x and " in the ERP " in x for x in card["lines"])
    assert not any("sales_dw" in x or "erp_db" in x for x in card["lines"])
    texts = [c["text"] for c in p["chips"]]
    assert "What did Sweep find?" not in texts and "How did we do last month?" not in texts
    assert texts[0] == "Open the largest finding" and 1 <= len(texts) <= 3
