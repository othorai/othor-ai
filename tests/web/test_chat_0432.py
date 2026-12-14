# SPDX-License-Identifier: Apache-2.0
"""0.43.2 on the sample's 1 Nov night, from the 1 Dec live check: New chat's "From last night,
worth asking" (questions the chat answers, each with a quiet computed line, never a help
question); a question asked twice shows its card once; region asked of a number without region
gives the total first; phone numbers get a short reply that links the finding; how to add
someone to a brief links the brief's Recipients; a monthly goal says where the last month
stands; the bars of a chat chart carry their money."""

from __future__ import annotations

import datetime as dt
import re

import sqlalchemy as sa

from othor import tools
from othor.core.tenancy import tenant_scope
from othor.setup.models import ChatMessage
from tests.web.test_chat_turn import _ask, _ctx
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _turns(svc, cid, c):
    import uuid

    with svc.sf() as s, tenant_scope(cid):
        return [
            dict(m.proposal or {})
            for m in s.scalars(
                sa.select(ChatMessage)
                .where(ChatMessage.thread_id == uuid.UUID(c), ChatMessage.role == "ai")
                .order_by(ChatMessage.created_at)
            )
        ]


def test_worth_asking_from_last_night(night):  # noqa: F811
    from othor.chat import suggest

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        got = suggest.worth_asking(s, dt.date(2026, 11, 1))
    assert 1 <= len(got) <= 4
    for q in got:
        assert q["text"] and q["line"] and set(q) == {"text", "line"}
        assert q["text"] not in (suggest.HELP_BRIEF, suggest.HELP_SOURCE)
        assert "run #" not in q["line"]


def test_the_same_question_twice_shows_its_card_once(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Why did net revenue fall?")
    _ask(env, h, "Why did net revenue fall?", c)
    first, second = _turns(svc, cid, c)
    assert first["cards"] and not second["cards"]
    assert first["kicker"] == "Net revenue · Oct 2026"


def test_phone_numbers_and_how_to_add_someone_to_a_brief(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Give me the phone numbers of the customers who went quiet")
    (p,) = _turns(svc, cid, c)
    assert p["short"] and p["shape"] == "cant" and not p["cards"]
    assert p["lead"].startswith("I can't see phone numbers here.")
    assert p["links"] and p["links"][0]["url"].startswith(("/sweep/finding/", "/sweep"))
    c2 = _ask(env, h, "How do I add someone to a brief?")
    (p2,) = _turns(svc, cid, c2)
    assert p2["short"] and "**Recipients**" in p2["lead"]
    assert re.fullmatch(r"/brief\?panel=share&b=[0-9a-f-]+", p2["links"][0]["url"])
    r = env.client.get(h + p2["links"][0]["url"])
    assert r.status_code == 200 and "Recipients" in r.text
    # the panel draws the link under the reply
    from tests.web.test_chat_turn import _panel

    page = _panel(env, h, c2)
    assert "Go to Morning Brief › Recipients" in page  # 0.43.3: the link with its arrow icon


def test_a_stored_answer_reads_as_words_and_suggestions_are_answerable(night):  # noqa: F811
    """The 19 Nov "update on numbers": a raw comparison reads as its words, "1 months" as "1
    month", a "no finished run yet" card beside figures and a bare card are not shown; the
    panel's Try asking never offers a help question the chat can't answer."""
    import uuid

    from othor.chat import suggest
    from othor.setup.models import ChatThread
    from tests.web.test_chat_turn import _panel

    env, h, cid, _rid, svc = night
    c = _ask(env, h, "How did we do last month?")
    with svc.sf() as s, tenant_scope(cid):
        t = s.get(ChatThread, uuid.UUID(c))
        s.add(ChatMessage(thread_id=t.id, role="user", text="update on numbers"))
        s.flush()
        cards = [
            {"tool": "numbers", "title": "Your numbers", "facts": [["Net revenue", "₹4.77 Cr"]]},
            {
                "tool": "metric",
                "title": "revenue",
                "facts": [],
                "empty": "There's no finished run yet.",
            },
            {"tool": "metric", "title": "Export revenue", "facts": []},
            {
                "tool": "metric",
                "title": "Net revenue",
                "facts": [["Compared", "{'kind': 'history', 'text': '1 months of history'}"]],
            },
        ]
        s.add(
            ChatMessage(
                thread_id=t.id,
                role="ai",
                text="Net revenue is ₹4.77 Cr.",
                proposal={
                    "kind": "turn",
                    "shape": "answer",
                    "lead": "Net revenue is ₹4.77 Cr.",
                    "cards": cards,
                },
            )
        )
        s.commit()
    page = _panel(env, h, c)
    assert "{'kind'" not in page and "1 months" not in page  # 0.43.3: one evidence, words only
    assert "no finished run yet" not in page and ">Export revenue<" not in page
    fresh = env.client.get(h + "/home?panel=othor&subject=ask").text
    assert suggest.HELP_BRIEF not in fresh and suggest.HELP_SOURCE not in fresh


def test_a_breakdown_the_number_lacks_gives_the_totals_first(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        c = tools.call(
            _ctx(s, svc, cid),
            "compare",
            {"metric": "net_revenue", "a": "2026-10", "b": "2026-09", "by": "product family"},
            actor="t",
        ).as_json()
        s.rollback()
    ny = c["data"]["not_yet"]
    assert re.fullmatch(
        r"Net revenue was ₹[\d.]+ Cr in Oct 2026, against ₹[\d.]+ Cr in Sep 2026\. "
        r"By product family I can't split it yet\.",
        ny["lead"],
    )
    assert c["table"]["columns"] == ["Net revenue", "Sep 2026", "Oct 2026", "Change"]
    assert ny["more"] == [] and c["draft"]


def test_a_monthly_goal_says_where_the_last_month_stands(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        d = tools.call(
            _ctx(s, svc, cid),
            "draft_goal",
            {
                "metric": "net_revenue",
                "target": "5 Cr",
                "said": "net revenue at least ₹5 Cr every month",
                "period": "month",
            },
            actor="t",
        ).draft
        s.rollback()
    assert any(
        re.fullmatch(r"October came in at ₹[\d.]+ Cr, (above|below) the new floor\.", t)
        for t in d["touches"]
    )
    assert d["why_line"]


def test_the_chat_chart_bars_carry_their_money(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        why = tools.call(_ctx(s, svc, cid), "why_changed", {"metric": "net_revenue"}, actor="t")
        s.rollback()
    assert all(re.match(r"[+−]₹[\d.,]+( L| Cr)?$", c["label"]) for c in why.chart["categories"])


def test_stop_sets_a_running_turn_aside_and_the_box_says_enter_to_send(night):  # noqa: F811
    """0.43.2: while a turn runs, Stop is in Send's place; Stop marks the turn stopped in place
    ("Stopped.", Ask again) and a turn finishing later leaves it as it is."""
    import uuid

    from othor.chat import ask
    from othor.setup.models import ChatThread
    from tests.web.test_chat_turn import BACK, _panel
    from tests.web.test_in_place import _post

    env, h, cid, _rid, svc = night
    c = _ask(env, h, "Why did net revenue fall?")
    with svc.sf() as s, tenant_scope(cid):
        t = s.get(ChatThread, uuid.UUID(c))
        b = ask.begin(s, t, "And West?")
        s.commit()
        mid = str(b.message_id)
    page = _panel(env, h, c)
    assert f'formaction="/othor/turn/{mid}/stop"' in page and "Enter to send" not in page
    _post(env, h, f"/othor/turn/{mid}/stop", {"back": BACK + f"&c={c}"})
    page = _panel(env, h, c)
    assert "Stopped." in page and "Ask again" in page and "/stop" not in page
    with svc.sf() as s, tenant_scope(cid):
        assert ask.stop(s, uuid.UUID(mid)) is False  # once only
        m = s.get(ChatMessage, uuid.UUID(mid))
        assert (m.proposal or {}).get("kind") == "stopped"
