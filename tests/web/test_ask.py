# SPDX-License-Identifier: Apache-2.0
"""Ask v0.1 (0.26, M26.6) on the sample night: a question is routed to one read-only tool, the
tool runs through the one gate (schema, role, audit event), the card's figures are code's, and a
worded answer with a figure the card doesn't hold is not shown. Without a model, the question's
words find the tool. A change request points to Tell Othor AI."""

from __future__ import annotations

import json

import pytest
import sqlalchemy as sa

from othor import tools
from othor.ai.gateway import ProviderReply
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

BACK = "/home?panel=othor&subject=ask"


def _fake(monkeypatch, outs):
    from othor.web.routes import othor_chat as routes

    it = iter(outs)

    class Fake:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):
            return ProviderReply(json.dumps(next(it)), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Fake())


def _turn(**kw):
    """A recorded `chat_turn` v1 output (Chat 2.0, 0.43: Ask runs on the guided-answer loop)."""
    base = {"step": "", "tool": "", "args_json": "{}", "lead": "", "story": "", "question": ""}
    return {**base, "choices": [], "missing": "", "next": [], **kw}


def _events(svc, cid):
    with svc.sf() as s, tenant_scope(cid):
        return list(s.scalars(sa.select(Event).where(Event.action == "tool.called")))


def test_a_question_is_answered_from_a_tools_card(night, monkeypatch):  # noqa: F811
    env, h, cid, _rid, svc = night
    page = env.client.get(h + BACK).text
    # 0.43.2: opened fresh, the new chat: the box, four questions from last night; 0.45 (owner,
    # 3 Dec 2026): no company line, heading or description above the box
    assert "in your own words" not in page and "ask-hello-t" not in page
    assert ">From last night<" in page and 'class="ans-pill"' in page  # 3 Dec: pills
    _fake(
        monkeypatch,
        [
            _turn(step="tool", tool="findings", args_json='{"limit": 3}'),
            _turn(step="answer", lead="Sweep found 999 problems."),  # a figure no card holds
        ],
    )
    r = _post(env, h, "/othor/reply", {"subject": "ask", "text": "what's wrong?", "back": BACK})
    page = r.text.split('id="othor-chat"', 1)[1]  # 0.43: lands in its conversation
    assert "What Sweep found" in page and "How this was worked out" in page
    # Chat 2.0: the dropped lead gives way to code's first line, the card's own (0.43.2: the
    # answer's anatomy, no box)
    assert "999 problems" not in page and 'class="ans-verdict"' in page
    (ev,) = _events(svc, cid)
    assert ev.after["tool"] == "findings" and ev.after["args"] == {"limit": 3}
    assert ev.after["via"] == "chat" and ev.after["run"]


def test_without_a_model_the_words_find_the_tool(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    r = _post(env, h, "/othor/reply", {"subject": "ask", "text": "show my numbers", "back": BACK})
    page = r.text
    assert "Your numbers" in page  # 0.43.2: the card's title is the evidence's caps label
    assert [e.after["tool"] for e in _events(svc, cid)] == ["numbers"]


def test_a_change_request_is_drafted_in_the_business_model_chat(night, monkeypatch):  # noqa: F811
    """Context-aware (owner, 18 Nov 2026): a change asked for in Ask is drafted at once in the
    Business Model chat; nothing is applied; no read tool is called."""
    env, h, cid, _rid, svc = night
    change = {
        "op": "put",
        "type": "business_fact",
        "key": "kochi_invoicing",
        "body_json": '{"text": "Kochi plant starts invoicing in December", "kind": "other"}',
    }
    _fake(
        monkeypatch,
        [
            _turn(step="change"),
            {"changes": [change], "reply": "Noted.", "clarify": None},
        ],
    )
    r = _post(
        env,
        h,
        "/othor/reply",
        {"subject": "ask", "text": "Kochi invoices from December", "back": BACK},
    )
    page = r.text
    assert "drafted that as a change" in page and "Review the change" in page
    assert not _events(svc, cid)
    draft = env.client.get(h + "/ontology?panel=othor&subject=ontology").text
    assert "Kochi plant starts invoicing in December" in draft and "Apply 1 change" in draft


def test_the_gate_refuses_before_anything_runs(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        from othor.core.models import Company

        ctx = tools.Ctx(s, svc.settings, s.get(Company, cid), None)
        for name, args, role in (
            ("nope", {}, "admin"),
            ("numbers", {"limit": "all"}, "admin"),
            ("numbers", {"limit": 500}, "admin"),
            ("numbers", {"sql": "select 1"}, "admin"),
            ("metric", {}, "admin"),
            ("numbers", {}, "viewer"),
        ):
            with pytest.raises(tools.Refused):
                tools.call(ctx, name, args, actor="t", role=role)
        s.commit()
    assert not _events(svc, cid)
    names = [t["name"] for t in tools.listing()]
    assert names == sorted(names) and {"numbers", "metric", "findings"} <= set(names)
    for t in tools.listing():  # every schema closes its arguments (nothing else passes)
        assert t["args_schema"].get("additionalProperties") is False, t["name"]


def test_the_four_home_tools_answer_from_homes_own_view(night):  # noqa: F811
    """0.26.2 (items 1–4): today's brief, System Health, Intelligence and what's ahead, each read
    from the view Home shows (so they never disagree), picked by the question's words."""
    env, h, cid, _rid, svc = night
    home = env.client.get(h + "/home").text
    asks = {
        "what does today's brief say?": ("brief", "Today's briefs"),
        "how healthy is everything?": ("system_health", "System Health"),
        "how much intelligence do we have?": ("intelligence", "How much Sweep can check"),
        "what is coming up next week?": ("whats_ahead", "The next weeks"),
    }
    pages = {}
    for q, (tool, title) in asks.items():  # 0.43: each a conversation of its own
        r = _post(env, h, "/othor/reply", {"subject": "ask", "text": q, "back": BACK})
        import html

        pages[tool] = r.text
        assert title in html.unescape(r.text), q
    assert [e.after["tool"] for e in _events(svc, cid)] == [t for t, _ in asks.values()]
    page = pages["intelligence"]
    # the Intelligence card says the same share as the top bar's ring
    import re

    pct = re.search(r'aria-label="Intelligence at (\d+)%"', home).group(1)
    assert f">{pct}%<" in page  # the card's figure, as the evidence shows it


def test_big_picture_and_numbers_tools_say_what_each_number_is(night):  # noqa: F811
    """0.27.3: the Big Picture report as stored (no model call), and numbers that say whether
    they're a total for a period or a balance on a day."""
    import datetime as dt

    from othor.briefs.models import BigPicture
    from othor.core.models import Company

    _env, _h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        company = s.get(Company, cid)
        ctx = tools.Ctx(s, svc.settings, company, dt.date(2026, 11, 1))
        empty = tools.call(ctx, "big_picture", {}, actor="t")
        assert "No Big Picture report yet" in empty.empty
        s.add(
            BigPicture(
                company_id=cid,
                workspace_id=cid,
                run_id=rid,
                language="en",
                body={
                    "one_line": [{"t": "Sales held up; cash is slower."}],
                    "summary": [[{"t": "Net revenue rose "}, {"t": "3%", "href": "#k"}]],
                    "kpis": [{"label": "Net revenue", "value": "₹4.77 Cr"}],
                    "findings": [],
                    "stakes": [],
                    "look_first": [{"text": [{"t": "Overdue in the South"}]}],
                },
                prompt="big_picture@v1",
                input_hash="x",
                guard="passed",
            )
        )
        s.flush()
        card = tools.call(ctx, "big_picture", {}, actor="t")
        assert card.title == "This morning's Big Picture"
        assert card.facts == [("Net revenue", "₹4.77 Cr")]
        assert card.lines[:2] == ["Sales held up; cash is slower.", "Net revenue rose 3%"]
        assert "Look first: Overdue in the South" in card.lines
        nums = tools.call(ctx, "numbers", {"limit": 40}, actor="t")
        words = " ".join(v for _k, v in nums.facts)
        assert "total for" in words and ("balance on" in words or "balance at" in words)
        s.rollback()


def test_big_picture_of_an_older_run_is_never_read_as_this_mornings(night):  # noqa: F811
    """#279 (0.47.1, ABG demo): "What should I look at first today?" quoted an older run's Big
    Picture (₹48.3 Cr at risk, findings resolved since) as "this morning's", beside the brief's
    and Sweep's figures. The tool reads last night's report alone, as the Big Picture page does."""
    import datetime as dt

    from othor.briefs.models import BigPicture
    from othor.core.models import Company
    from othor.engine.models import Run

    _env, _h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        company = s.get(Company, cid)
        ctx = tools.Ctx(s, svc.settings, company, dt.date(2026, 11, 1))
        old = s.get(Run, rid)
        s.add(
            BigPicture(
                company_id=cid,
                workspace_id=cid,
                run_id=rid,
                language="en",
                body={
                    "one_line": [{"t": "Old night."}],
                    "kpis": [],
                    "findings": [],
                    "stakes": [{"value": "₹48.3 Cr", "unit": "at risk", "desc": [{"t": "scans"}]}],
                    "look_first": [],
                },
                prompt="big_picture@v1",
                input_hash="x",
                guard="passed",
            )
        )
        newer = Run(
            company_id=cid,
            workspace_id=cid,
            number=old.number + 1,
            kind="nightly",
            run_date=old.run_date + dt.timedelta(days=1),
            spec_id=old.spec_id,
            image_version=old.image_version,
            started_at=old.started_at,
            ended_at=old.ended_at,
            status="done",
        )
        s.add(newer)
        s.flush()
        card = tools.call(ctx, "big_picture", {}, actor="t")
        assert "No Big Picture report yet" in card.empty
        assert not any("48.3" in x for x in card.lines)
        s.add(
            BigPicture(
                company_id=cid,
                workspace_id=cid,
                run_id=newer.id,
                language="en",
                body={
                    "one_line": [{"t": "Last night."}],
                    "kpis": [],
                    "findings": [],
                    "stakes": [{"value": "₹31.3 L", "unit": "at risk", "desc": [{"t": "scans"}]}],
                    "look_first": [],
                },
                prompt="big_picture@v1",
                input_hash="y",
                guard="passed",
            )
        )
        s.flush()
        card = tools.call(ctx, "big_picture", {}, actor="t")
        assert card.provenance["run"] == newer.number
        assert "At stake: ₹31.3 L at risk · scans" in card.lines
        assert not any("48.3" in x for x in card.lines)
        s.rollback()


def test_a_word_that_fits_several_numbers_offers_them_all(night):  # noqa: F811
    """#93/#94 (owner, 19 Nov 2026): "revenue" answered with Export revenue alone and "no
    finished run yet"; "Net revenue" showed a raw dict under Compared and an ISO date. Now a word
    that fits several numbers lists them with their values, and one number reads plainly."""
    import datetime as dt

    from othor.core.models import Company

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = tools.Ctx(s, svc.settings, s.get(Company, cid), dt.date(2026, 11, 1))
        many = tools.call(ctx, "metric", {"metric": "dispatch"}, actor="t")
        names = [k for k, _ in many.facts]
        assert {"Dispatch time", "Metres dispatched"} <= set(names) and not many.empty
        one = tools.call(ctx, "metric", {"metric": "Net revenue"}, actor="t")
        text = " ".join(v for _, v in one.facts)
        assert one.title == "Net revenue" and "{" not in text and "2026-" not in text
        assert "No finished run" not in one.empty and not one.empty
