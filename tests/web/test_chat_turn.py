# SPDX-License-Identifier: Apache-2.0
"""Chat 2.0 (0.43, M43.4/M43.5) on the sample's 1 Nov night: the five new read tools compute from
what the night stored (the planted October: South down, West up, docs/11), the "not available
yet" reply drafts a breakdown that a dry run of the compiler confirms, the guided turn shows its
lead, evidence card, chart, provenance and chips in the Ask panel, with a model (recorded outputs)
and without one, and Apply on the draft writes one Business Model version in place."""

from __future__ import annotations

import datetime as dt
import html
import json
import re

import sqlalchemy as sa

from othor import tools
from othor.ai.gateway import ProviderReply
from othor.core.models import Company, Event
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

BACK = "/home?panel=othor&subject=ask"


def _ctx(s, svc, cid):
    return tools.Ctx(s, svc.settings, s.get(Company, cid), dt.date(2026, 11, 1))


def _fake(monkeypatch, outs):
    from othor.web.routes import othor_chat as routes

    it = iter(outs)

    class Fake:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):
            return ProviderReply(json.dumps(next(it)), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Fake())


def step(**kw):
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


def _panel(env, h, c=""):
    """The quick panel with this conversation open (0.43: each person's own conversations;
    a reply lands in its conversation, `c` in the address it redirects to)."""
    url = h + BACK + (f"&c={c}" if c else "")
    return html.unescape(env.client.get(url).text.split('id="othor-chat"', 1)[1])


def _c(r):
    """The conversation a reply landed in (the redirect's `c`)."""
    from urllib.parse import parse_qs, urlsplit

    return parse_qs(urlsplit(str(r.url)).query)["c"][0]


def _ask(env, h, text, c=""):
    r = _post(env, h, "/othor/reply", {"subject": "ask", "text": text, "back": BACK, "c": c})
    return _c(r)


def test_the_read_tools_on_the_sample_night(night):  # noqa: F811
    from othor.charts.spec import ChartSpec
    from othor.charts.svg import render_svg

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        why = tools.call(ctx, "why_changed", {"metric": "Net revenue"}, actor="t")
        facts = dict(why.facts)
        assert why.title == "Why Net revenue moved · Oct 2026"
        assert facts["Largest fall"].startswith("South · down") and facts[
            "Largest gain"
        ].startswith("West · up")
        assert facts["Change on Sep 2026"].startswith("down ")
        assert why.table["columns"] == ["Region", "Sep 2026", "Oct 2026", "Change"]
        assert why.table["total"][2] == facts["Net revenue · Oct 2026"]
        assert [r[0] for r in why.table["lines"][:2]] == ["South", "West"]
        spec = ChartSpec.from_dict(why.chart)
        assert spec.kind == "bars_contribution" and spec.categories[-1].total
        assert render_svg(spec, (560, 200)).startswith("<svg")
        pv = why.provenance
        assert pv["sql"] and pv["version"] and pv["run"] and pv["name"] == "Net revenue"
        assert why.focus == {"metric": "net_revenue", "period": "2026-10-01", "by": "region"}
        from othor.chat import chips

        names = {t["name"] for t in tools.listing()}
        assert why.chips and all(chips.valid(c, names) for c in why.chips)

        by = tools.call(ctx, "breakdown", {"metric": "net_revenue", "by": "region"}, actor="t")
        assert by.table["columns"] == ["Region", "Net revenue", "Share"]
        assert by.table["lines"][0][0] == "West" and by.focus["by"] == "region"

        cmp_ = tools.call(ctx, "compare", {"metric": "net_revenue"}, actor="t")
        assert cmp_.title == "Net revenue · Oct 2026 against Oct 2025"

        d = tools.call(ctx, "definition", {"metric": "net_revenue"}, actor="t")
        fd = dict(d.facts)
        assert fd["Broken down by"] == "region, segment, customer, plant" and fd["Set by"]
        assert fd["Business Model"].startswith("version ")

        g = tools.call(ctx, "goal_status", {"goal": "net revenue"}, actor="t")
        assert g.data["goal"] == "fy27_net_revenue" and dict(g.facts)["Where it's heading"]
        assert len(tools.call(ctx, "goal_status", {}, actor="t").facts) == 3

        amb = tools.call(ctx, "why_changed", {"metric": "revenue"}, actor="t")
        assert {"net_revenue", "line_revenue"} <= {x["key"] for x in amb.data["ambiguous"]}
        s.rollback()


def test_not_available_yet_drafts_a_breakdown_the_compiler_accepts(night):  # noqa: F811
    """Plan 6e: net revenue by product family isn't computed; the reply shows net revenue by
    region and invoiced line value by product family for Jul–Sep, says why, and drafts the
    change (credit notes and rebates split as plant already is). Apply writes one version and the
    compiled spec then works net revenue out by product family."""
    from othor.chat.tools_registry import apply_draft
    from othor.ontology.compiler import compile_version

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        c = tools.call(
            ctx,
            "breakdown",
            {
                "metric": "net_revenue",
                "by": "product family",
                "period": "2026-07",
                "until": "2026-09",
            },
            actor="t",
        ).as_json()
        ny = c["data"]["not_yet"]
        assert ny["span"] == "Jul–Sep 2026" and "Invoiced line value" in ny["why"]
        # 0.43.2: the total for the periods asked first, then the honest limit; another
        # number's breakdown never pads it
        assert c["title"] == "Net revenue · Jul–Sep 2026" and ny["more"] == []
        assert c["table"]["lines"][0][0] == "All product families"
        assert re.fullmatch(
            r"Net revenue was ₹[\d.]+ Cr in Jul–Sep 2026\. By product family I can't split it "
            r"yet\.",
            ny["lead"],
        )
        d = c["draft"]
        assert d["ok"] and d["title"] == "Change to Net revenue"
        rows = {r[0]: r for r in d["rows"]}
        assert rows["Broken down by"][2].endswith("product family")
        assert rows["First figures"][2] == "after tonight's run"
        assert any(r[2] == "split as plant already is" for r in d["rows"])
        assert "Run again" not in json.dumps(c) and "Refresh everything" not in json.dumps(c)
        assert d["state"] == "waiting" and d["version"]
        from othor.chat.tools_registry import CHANGED, Refused

        try:  # a stored draft checked against an older Business Model is never applied
            apply_draft(s, ctx.company, {**d, "version": d["version"] - 1}, actor="t")
            raise AssertionError("a stale draft was applied")
        except Refused as e:
            assert str(e) == CHANGED
        v = apply_draft(s, ctx.company, d, actor="t")
        assert v is not None
        spec = compile_version(s, ctx.company)
        assert "product_family" in spec.compiled["metrics"]["net_revenue"]["breakdowns"]
        s.rollback()


def test_a_guided_answer_in_the_ask_panel(night, monkeypatch):  # noqa: F811
    env, h, cid, _rid, svc = night
    _fake(
        monkeypatch,
        [
            step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
            step(
                step="answer",
                lead="Net revenue was **{n1}** in October, {n2} on September.",
                story="South fell while West grew. It fell by 9 crore.",
                next=[0],
            ),
        ],
    )
    c = _ask(env, h, "Why did net revenue fall?")
    page = _panel(env, h, c)
    assert re.search(
        r"Net revenue was <b>₹[\d.]+ Cr</b> in October, down ₹[\d.]+ L on September\.", page
    )
    assert "9 crore" not in page  # a figure no tool gave is never shown
    assert "Why Net revenue moved · Oct 2026" in page and "<svg" in page
    assert "How this was worked out" in page and "SELECT" in page
    # 3 Dec 2026 (owner): what to do next as pills, with no labels, lines or "Not quite right"
    assert 'class="ans-next"' in page and 'class="ans-pill' in page
    for gone in ("Ask next", ">Go to<", "Not quite right", "Enter to send"):
        assert gone not in page, gone
    with svc.sf() as s, tenant_scope(cid):
        ev = s.scalars(sa.select(Event).where(Event.action == "tool.called")).all()
        assert [e.after["tool"] for e in ev] == ["why_changed"] and ev[0].after["via"] == "chat"
        asked = s.scalars(sa.select(Event).where(Event.action == "othor_chat.asked")).one()
        assert asked.after["shape"] == "answer" and asked.after["tools"] == ["why_changed"]


def test_without_a_model_code_routes_asks_one_question_and_answers(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    c = _ask(env, h, "Why did net revenue fall?")
    page = _panel(env, h, c)
    assert "Why Net revenue moved · Oct 2026" in page and "Largest fall: South" in page
    assert _ask(env, h, "Show me revenue", c) == c  # a follow-up stays in the conversation
    page = _panel(env, h, c)
    assert "Which one do you mean?" in page and "Something else" in page
    assert _ask(env, h, "Invoiced line value", c) == c
    page = _panel(env, h, c)
    assert "Why Invoiced line value moved" in page


def test_not_available_yet_in_the_panel_then_apply_in_place(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Show net revenue by product family")
    page = _panel(env, h, c)
    assert "By product family I can't split it yet." in page
    assert "the night works out" in page  # 0.43.2: the limit, in the reason
    assert "Change to Net revenue" in page and ">Apply<" in page
    assert "Refresh everything" not in page and "Run again" not in page
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', page).group(1)
    assert f'name="c" value="{c}"' in page  # Apply carries the conversation
    r = _post(env, h, "/othor/turn/apply", {"message": mid, "back": BACK + f"&c={c}", "c": c})
    assert r.status_code in (200, 303) and _c(r) == c
    page = _panel(env, h, c)
    assert "Applied as Business Model version" in page
    assert "will be ready after tonight's run" in page and ">Apply<" not in page
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalars(sa.select(Event).where(Event.action == "chat.draft_applied")).one()


def test_every_open_chip_prefix_is_a_page_the_app_serves(night):  # noqa: F811
    from othor.chat.chips import OPEN_PREFIXES

    env, h, _cid, _rid, _svc = night
    for p in OPEN_PREFIXES:
        r = env.client.get(h + p, follow_redirects=False)
        assert r.status_code in (200, 303, 307), (p, r.status_code)


def test_the_turn_partial_drops_into_part_3s_answer_body(night):  # noqa: F811
    """Part 3's include point calls `turn_answer(m, p, csrf)`: a stored turn renders from the
    message alone (cards, chips posting `c`, the draft's Apply carrying `c`)."""
    from othor.chat import turn as T
    from othor.web.templating import templates

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        t = T.no_model(ctx, "Show net revenue by product family", actor="t", focus={})
        s.rollback()
    m = {"id": "00000000-0000-0000-0000-000000000001", "kind": "turn", "proposal": t.proposal()}
    p = {"subject": "ask", "c": "conv-1", "here": "/ask?c=conv-1", "page": True}
    macro = templates.env.get_template("components/chat_cards.html").module.turn_answer
    out = html.unescape(str(macro(m, p, "tok")))
    assert "By product family I can't split it yet." in out and "Change to Net revenue" in out
    assert out.count('name="c" value="conv-1"') >= 2  # the chips and Apply both post `c`


# --- part 2 inside part 3's conversations (0.43 integration) -------------------------------------


def _ask_page(env, h, c=""):
    return html.unescape(env.client.get(h + "/ask" + (f"?c={c}&go=1" if c else "")).text)


def test_a_draft_waiting_then_applied_on_the_ask_page(night):  # noqa: F811
    """The draft lands in the person's own conversation on the page; the column marks it "Draft
    waiting"; Apply in place (from the page, carrying `c`) stores it applied and the marker
    clears."""
    env, h, cid, _rid, svc = night
    tok = env.csrf(h + "/ask")
    r = env.client.post(
        h + "/othor/reply",
        data={
            "csrf": tok,
            "subject": "ask",
            "text": "Show net revenue by product family",
            "back": "/ask",
        },
    )
    c = _c(r)
    assert str(r.url).endswith(f"/ask?c={c}")
    page = _ask_page(env, h, c)
    assert "Change to Net revenue" in page and "Draft waiting" in page
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', page).group(1)
    assert f'name="back" value="/ask?c={c}"' in page
    r = _post(env, h, "/othor/turn/apply", {"message": mid, "back": f"/ask?c={c}", "c": c})
    assert _c(r) == c
    page = _ask_page(env, h, c)
    assert "Applied as Business Model version" in page and "Draft waiting" not in page
    from othor.setup.models import ChatMessage

    with svc.sf() as s, tenant_scope(cid):
        m = s.get(ChatMessage, __import__("uuid").UUID(mid))
        assert m.applied and m.proposal["draft"]["state"] == "applied"


def test_a_draft_that_moved_on_says_ask_again(night):  # noqa: F811
    """A stored draft checked against an older Business Model: shown "This has changed since;
    ask again" without Apply, not counted as waiting; Apply refuses it and stores it stale."""
    from othor.ontology import service
    from othor.setup.models import ChatMessage

    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Show net revenue by product family")
    page = _panel(env, h, c)
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', page).group(1)
    with svc.sf() as s, tenant_scope(cid):  # the Business Model moves on meanwhile
        service.apply(
            s,
            [service.put("business_fact", "kochi", {"text": "Kochi opens", "kind": "other"})],
            actor="t",
            reason="t",
        )
        s.commit()
    page = _panel(env, h, c)
    assert "This has changed since; ask again." in page and ">Apply<" not in page
    assert "Draft waiting" not in _ask_page(env, h)
    _post(env, h, "/othor/turn/apply", {"message": mid, "back": BACK + f"&c={c}", "c": c})
    with svc.sf() as s, tenant_scope(cid):
        m = s.get(ChatMessage, __import__("uuid").UUID(mid))
        assert not m.applied and m.proposal["draft"]["state"] == "stale"
        assert not s.scalars(sa.select(Event).where(Event.action == "chat.draft_applied")).all()


def test_apply_is_refused_in_someone_elses_conversation(night):  # noqa: F811
    from othor.setup.models import ChatThread

    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Show net revenue by product family")
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', _panel(env, h, c)).group(1)
    with svc.sf() as s, tenant_scope(cid):
        t = s.get(ChatThread, __import__("uuid").UUID(c))
        t.user_id = __import__("uuid").uuid4()  # now another person's
        s.commit()
    _post(env, h, "/othor/turn/apply", {"message": mid, "back": BACK})
    assert env.client.get(h + f"/othor/turn/{mid}").status_code == 404
    with svc.sf() as s, tenant_scope(cid):
        assert not s.scalars(sa.select(Event).where(Event.action == "chat.draft_applied")).all()


def test_progress_lines_while_the_turn_runs(night, monkeypatch):  # noqa: F811
    """M43.7: the turn runs beside the request; the panel shows its progress lines through the
    1-second poll (GET /othor/turn/<id>), then the answer in their place, the poll gone."""
    import threading

    from othor.chat import turn_job
    from othor.web.routes import othor_chat as routes

    env, h, _cid, _rid, _svc = night
    monkeypatch.setattr(turn_job, "BACKGROUND", True)
    monkeypatch.setattr(turn_job, "WAIT_S", 0.0)
    go = threading.Event()
    outs = iter(
        [
            step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
            step(step="answer", lead="Net revenue was **{n1}** in October.", next=[0]),
        ]
    )

    class Slow:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):
            go.wait(30)
            return ProviderReply(json.dumps(next(outs)), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Slow())
    c = _ask(env, h, "Why did net revenue fall?")
    page = _panel(env, h, c)
    mid = re.search(r'id="oc-m-([0-9a-f-]+)" hx-get="/othor/turn/', page).group(1)
    assert 'hx-trigger="every 1s"' in page and "Reading last night's results…" in page
    go.set()
    turn_job.wait(mid)
    part = html.unescape(env.client.get(h + f"/othor/turn/{mid}?here=/home").text)
    assert "hx-trigger" not in part and "Why Net revenue moved · Oct 2026" in part
    # 0.43.2: one working line while it runs, no checklist left above the answer
    assert "Read last night's results" not in part and "Looked at why" not in part
    assert re.search(r"Net revenue was <b>₹[\d.]+ Cr</b> in October\.", part)


def test_a_turn_that_never_reported_back_offers_to_ask_again(night):  # noqa: F811
    import datetime as dt

    from othor.setup.models import ChatMessage, ChatThread

    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Why did net revenue fall?")
    with svc.sf() as s, tenant_scope(cid):
        t = s.get(ChatThread, __import__("uuid").UUID(c))
        old = (svc.clock() - dt.timedelta(hours=1)).isoformat()
        s.add(ChatMessage(thread_id=t.id, role="user", text="And West?"))
        s.add(
            ChatMessage(
                thread_id=t.id,
                role="ai",
                text="",
                proposal={
                    "kind": "pending",
                    "question": "And West?",
                    "progress": [],
                    "started": old,
                },
            )
        )
        s.commit()
    page = _panel(env, h, c)
    assert (
        "lost track of it" in page and "Ask again" in page and 'hx-trigger="every 1s"' not in page
    )


def test_the_page_youre_on_is_the_focus(night, monkeypatch):  # noqa: F811
    """0.43.3: the page goes with the question, hidden (no chip, no checkbox); a question that
    points at it ("this") goes to the model with where it was asked (othor.chat.scope)."""
    from othor.web.routes import othor_chat as routes

    env, h, _cid, _rid, _svc = night
    page = html.unescape(env.client.get(h + "/sweep?panel=othor&subject=ask").text)
    assert '<input type="hidden" name="page" value="/sweep">' in page
    seen = []
    outs = iter([step(step="cant", missing="That isn't something I can show.", next=[0])])

    class Fake:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):
            seen.append(json.dumps(messages))
            return ProviderReply(json.dumps(next(outs)), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Fake())
    _post(
        env,
        h,
        "/othor/reply",
        {"subject": "ask", "text": "What is this?", "page": "/sweep", "back": "/sweep"},
    )
    assert seen and "(Asked on Sweep)" in seen[0]


def test_the_business_model_chat_hands_a_change_to_a_draft_tool(night, monkeypatch):  # noqa: F811
    """M43.5: when the Business Model chat's own drafting drafts nothing, the line goes to the
    loop with the draft tools alone; the draft card replaces the empty reply, Apply in place."""
    from othor.chat import tools_registry as reg
    from othor.ontology import service
    from othor.tools import REGISTRY, Card, Tool

    env, h, cid, _rid, svc = night

    def _fact(ctx, args):
        d = reg.Draft(
            kind="fact",
            title="New fact",
            rows=[("Fact", "", str(args.get("text") or ""))],
            lead="Here's that as a fact for your Business Model.",
            changes=[
                {
                    "op": "put",
                    "type": "business_fact",
                    "key": "kochi_invoicing",
                    "body": {"text": str(args.get("text") or ""), "kind": "other"},
                }
            ],
            version=service.current_number(ctx.s),
        )
        return Card("draft_fact", "New fact", draft=d.as_json())

    schema = {
        "type": "object",
        "properties": {"text": {"type": "string", "maxLength": 200}},
        "required": ["text"],
        "additionalProperties": False,
    }
    from othor import tools as tools_mod

    tools_mod._load()
    monkeypatch.setitem(
        REGISTRY, "draft_fact", Tool("draft_fact", "Drafts a fact.", schema, _fact, kind="draft")
    )
    _fake(
        monkeypatch,
        [
            {"changes": [], "reply": "Noted.", "clarify": None},  # its own drafting: nothing
            step(
                step="tool", tool="draft_fact", args_json='{"text": "Kochi invoices from December"}'
            ),
        ],
    )
    back = "/ontology?panel=othor&subject=ontology"
    _post(
        env,
        h,
        "/othor/reply",
        {"subject": "ontology", "text": "Kochi invoices from December", "back": back},
    )
    page = html.unescape(env.client.get(h + back).text)
    assert "Here's that as a fact for your Business Model." in page and ">Apply<" in page
    assert "Noted." not in page
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', page).group(1)
    _post(env, h, "/othor/turn/apply", {"message": mid, "back": back})
    page = html.unescape(env.client.get(h + back).text)
    assert "Applied as Business Model version" in page
    with svc.sf() as s, tenant_scope(cid):
        assert any(r.key == "kochi_invoicing" for r in service.active(s, ["business_fact"]))
        drafted = s.scalars(sa.select(Event).where(Event.action == "othor_chat.drafted")).all()
        assert [e.after["tools"] for e in drafted if "tools" in e.after] == [["draft_fact"]]


def test_ask_drafts_a_monthly_goal_through_part_1s_tool(night, monkeypatch):  # noqa: F811
    """A change request in Ask reaches part 1's draft_goal on the loop: the draft card in the
    person's conversation, Apply in place writes the goal, the marker clears."""
    from othor.ontology import service

    env, h, cid, _rid, svc = night
    said = "Set a goal: net revenue at least ₹5 Cr each month"
    args = {"metric": "net_revenue", "target": "₹5 Cr", "said": said, "period": "month"}
    _fake(monkeypatch, [step(step="tool", tool="draft_goal", args_json=json.dumps(args))])
    c = _ask(env, h, said)
    page = _panel(env, h, c)
    assert 'class="ans-draft' in page and ">Apply<" in page
    assert "Draft waiting" in _ask_page(env, h)
    mid = re.search(r'name="message" value="([0-9a-f-]+)"', page).group(1)
    with svc.sf() as s, tenant_scope(cid):
        before = {r.key for r in service.active(s, ["goal"])}
    _post(env, h, "/othor/turn/apply", {"message": mid, "back": BACK + f"&c={c}", "c": c})
    page = _panel(env, h, c)
    assert "Applied as Business Model version" in page and ">Apply<" not in page
    assert "Draft waiting" not in _ask_page(env, h)
    with svc.sf() as s, tenant_scope(cid):
        assert {r.key for r in service.active(s, ["goal"])} - before


def test_the_rest_of_the_customers_is_never_one_customer(night):  # noqa: F811
    """#275 (0.47): the breakdown cap's rest, summed by the night, reads "All other customers"
    and comes last, never ranked as the largest; the model is told it is the rest summed."""
    from othor.ai.slots import Slots
    from othor.chat import turn as T

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        card = tools.call(ctx, "breakdown", {"metric": "Net revenue", "by": "customer"}, actor="t")
    names = [r[0] for r in card.table["lines"]]
    assert not any(n == "Other" or n.startswith("Other ") for n in names)
    assert names[-1].startswith("All other customers")
    assert card.table["rest"] == names[-1]
    assert all(not n.startswith("All other") for n in names[:-1])
    assert not dict(card.facts)["Largest customer"].startswith("All other")
    seen = T.slot_card(card.as_json(), Slots())
    assert seen["table"]["rest_row"]["is"] == "the rest summed together, not one of them"
