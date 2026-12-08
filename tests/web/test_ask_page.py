# SPDX-License-Identifier: Apache-2.0
"""The Ask Othor AI page and the quick panel's history (Chat 2.0, 0.43; docs/plans/chat-2.0.md
6c, 6d; previews 03–14): the menu item after Home; first time (no search, no day groups, the
welcome, Try asking, Or ask me to, no phone History); a question starts a conversation titled by
code; coming back (Your last conversation, Try asking); a past conversation read-only with
Continue and Delete (Undo); search; the quick panel's Your last conversation, All conversations
and Open in full chat; and each person sees only their own conversations."""

from __future__ import annotations

import datetime as dt
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import sqlalchemy as sa

from othor.chat import suggest
from othor.core.models import AppUser, Company, Membership
from othor.core.tenancy import system_scope, tenant_scope
from othor.setup.models import ChatMessage, ChatThread
from tests.web.conftest import BASE, make_env, signup

Q1 = "Who holds most of the order book?"


def _cid(env: Any) -> uuid.UUID:
    svc = env.app.state.services
    with svc.sf() as s, system_scope("test"):
        return s.scalars(sa.select(Company.id).where(Company.slug == "indigothread")).one()


def _ask(env: Any, h: str, text: str, back: str = "/ask", c: str = "") -> Any:
    tok = env.csrf(h + "/ask")
    data = {"csrf": tok, "subject": "ask", "text": text, "back": back, **({"c": c} if c else {})}
    return env.client.post(h + "/othor/reply", data=data, follow_redirects=False)


def _c(r: Any) -> str:
    assert r.status_code == 303, r.text
    return parse_qs(urlsplit(r.headers["location"]).query)["c"][0]


def _threads(env: Any) -> list[ChatThread]:
    svc = env.app.state.services
    with svc.sf() as s, tenant_scope(_cid(env)):
        return list(s.scalars(sa.select(ChatThread).where(ChatThread.subject == "ask")))


def test_the_menu_item_is_hidden_for_now_and_the_page_still_works(tmp_path: Path) -> None:
    """0.43.1 (owner, 1 Dec 2026): Ask Othor AI leaves the side menu (desktop and phone share
    it) until the chat redesign in 0.43.2; /ask and the top bar's Ask Othor AI stay. One switch
    brings it back (`templating.NAV_HIDDEN`), and its icon stays in the nav's icon map."""
    from othor.web.templating import NAV_HIDDEN, NAV_ICONS

    assert {"ask"} == NAV_HIDDEN and NAV_ICONS["ask"] == "chat"
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        html = env.client.get(h + "/home").text
        nav = html.split('aria-label="Main"', 1)[1].split("</nav>", 1)[0]
        assert 'href="/home"' in nav and 'href="/ask"' not in nav
        assert nav.index('href="/home"') < nav.index('href="/action-plan"')
        assert "subject=ask" in html  # the top bar's Ask Othor AI
        page = env.client.get(h + "/ask")
        assert page.status_code == 200 and "Ask Othor AI" in page.text


def test_first_time_on_the_page(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        page = env.client.get(h + "/ask").text
        assert "Your conversations" in page and "New conversation" in page
        assert "Your conversations will appear here." in page
        assert 'type="search"' not in page and ">Today<" not in page  # nothing to search yet
        assert "Ask Othor AI anything about your business" in page
        assert "Your last conversation" not in page
        assert "Try asking" in page and "Or ask me to" in page
        for q in suggest.NO_RUN:  # no night yet: questions about the setup
            assert q.replace("'", "&#39;") in page
        assert "Explain a finding" in page and "Draft a goal" in page and "Show me around" in page
        assert "e.g. “How did October go?”" in page and "autofocus" in page
        assert "data-ask-history" not in page  # no phone History before the first conversation
        assert "Open in full chat" not in page


def test_a_question_starts_a_conversation_titled_by_code(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        r = _ask(env, h, Q1 + "\nAnd which region?")
        c = _c(r)
        assert r.headers["location"] == f"/ask?c={c}"
        page = env.client.get(h + r.headers["location"]).text
        assert f'<p class="msg-user">{Q1}\nAnd which region?</p>' in page or Q1 in page
        assert re.search(r'class="msg-user"', page)
        # the column: searchable, grouped by day, the new conversation titled from its first line
        assert 'type="search"' in page and ">Today<" in page
        assert f'href="/ask?c={c}"' in page and "is-on" in page
        assert "Your conversations will appear here." not in page
        assert "data-ask-history" in page  # the phone's History, now that there's one
        assert "Ask about your business, or how to do something" in page  # the box stays
        (t,) = _threads(env)
        assert t.title == Q1 and t.user_id is not None
        # an empty question starts nothing
        _ask(env, h, "   ")
        assert len(_threads(env)) == 1


def test_coming_back_shows_your_last_conversation(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        c = _c(_ask(env, h, Q1))
        page = env.client.get(h + "/ask").text
        assert "What would you like to know?" in page
        assert "Your last conversation" in page and "Continue" in page and Q1 in page
        assert f'href="/ask?c={c}&amp;go=1"' in page
        assert "Try asking" in page and "Or ask me to" not in page


def test_a_past_conversation_is_read_only_until_continue(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        c = _c(_ask(env, h, Q1))
        svc = env.app.state.services
        with svc.sf() as s, tenant_scope(_cid(env)):
            for m in s.scalars(sa.select(ChatMessage).where(ChatMessage.thread_id == uuid.UUID(c))):
                m.created_at = env.clock.t - dt.timedelta(days=2)  # before the app's today
            s.commit()
        page = env.client.get(h + f"/ask?c={c}").text
        assert "as it was then; numbers are from that night" in page
        assert "Ask more and I&#39;ll use last night&#39;s numbers." in page or (
            "Ask more and I'll use last night's numbers." in page
        )
        assert ">Continue<" in page and ">Delete<" in page
        assert 'id="oc-reply"' not in page and "ask-reply" not in page  # no box until Continue
        page = env.client.get(h + f"/ask?c={c}&go=1").text
        assert "ask-reply" in page and "as it was then" not in page
        # a follow-up keeps the conversation
        r = _ask(env, h, "And West?", c=c)
        assert _c(r) == c and len(_threads(env)) == 1


def test_delete_with_undo(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        c = _c(_ask(env, h, Q1))
        tok = env.csrf(h + "/ask")
        r = env.client.post(h + f"/ask/{c}/delete", data={"csrf": tok}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == f"/ask?deleted={c}"
        page = env.client.get(h + r.headers["location"]).text
        assert "Conversation deleted" in page and f'action="/ask/{c}/restore"' in page
        assert f'href="/ask?c={c}"' not in page
        (t,) = _threads(env)
        assert t.deleted_at is not None
        r = env.client.post(h + f"/ask/{c}/restore", data={"csrf": tok}, follow_redirects=False)
        assert r.headers["location"] == f"/ask?c={c}"
        assert _threads(env)[0].deleted_at is None
        assert [e.action for e in env.events("ask.conversation_deleted")]
        assert [e.action for e in env.events("ask.conversation_restored")]


def test_search_by_words(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        a = _c(_ask(env, h, Q1))
        b = _c(_ask(env, h, "Why did freight stop following dispatch?"))
        page = env.client.get(h + "/ask?q=freight").text
        listed = page.split('id="ask-list"', 1)[1].split("</nav>", 1)[0]
        assert f"c={b}" in listed and f"c={a}" not in listed
        page = env.client.get(h + "/ask?q=nothing+like+this").text
        assert "No conversations match" in page


def test_the_side_panel_is_the_chat_with_recent(tmp_path: Path) -> None:
    """0.43.2 (owner, 1 Dec 2026): the chat lives in the side panel only. A new chat: the
    heading, the box, four questions from last night; no Recent before the very first chat. Then
    Recent in the header swaps the panel to Your chats (New chat, search, Today / Earlier, one
    line each); no "Open in full chat", no link to /ask."""
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        fresh = env.client.get(h + "/sweep?panel=othor&subject=ask").text
        # 0.45 (owner, 3 Dec 2026): the box first, no heading or description above it
        assert "in your own words" not in fresh and "data-enter-send" in fresh
        assert ">Recent<" not in fresh  # the very first chat: no history yet
        assert "data-enter-send" in fresh and "Enter to send" not in fresh  # 3 Dec: no hint
        r = _ask(env, h, Q1, back="/sweep?panel=othor&subject=ask")
        c = _c(r)
        assert r.headers["location"] == f"/sweep?panel=othor&subject=ask&c={c}"
        page = env.client.get(h + r.headers["location"]).text
        assert "Open in full chat" not in page and 'href="/ask' not in page
        assert f'name="c" value="{c}"' in page  # a follow-up stays in this conversation
        assert ">Recent<" in page and Q1 in page.split('class="ask-side-sub"', 1)[1][:200]
        fresh = env.client.get(h + "/home?panel=othor&subject=ask").text
        assert ">Recent<" in fresh and "New chat" in fresh
        recent = env.client.get(h + "/home?panel=othor&subject=ask&recent=1").text
        assert "Your chats" in recent and "1 chat<" in recent and ">Today<" in recent
        assert f'href="/home?panel=othor&amp;subject=ask&amp;c={c}"' in recent
        assert ">New chat<" in recent.replace("</svg>", "") and "Search your chats" in recent
        # the questions panel keeps working as before
        assert (
            'aria-label="Questions for you"'
            in env.client.get(h + "/home?panel=othor&subject=questions").text
        )


def _second_person(env: Any) -> None:
    """Ravi, an admin of the same company, signed in on the test client from now on."""
    svc = env.app.state.services
    cid = _cid(env)
    with svc.sf() as s, system_scope("test"):
        u = AppUser(email="ravi@indigothread.example", name="Ravi")
        s.add(u)
        s.flush()
        s.add(Membership(company_id=cid, workspace_id=cid, user_id=u.id, role="admin"))
        s.commit()
        uid = u.id
    token = svc.auth.create_session(uid, cid, "test")
    jar = env.client.cookies.jar
    for ck in [ck for ck in jar if ck.name == "othor_session"]:
        jar.clear(ck.domain, ck.path, ck.name)
    env.client.cookies.set("othor_session", token, domain=f"indigothread.{BASE}")


def test_each_person_sees_only_their_own(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as env:
        signup(env)
        h = env.host("indigothread")
        c = _c(_ask(env, h, Q1))
        _second_person(env)
        page = env.client.get(h + "/ask").text
        assert Q1 not in page and "Your conversations will appear here." in page
        page = env.client.get(h + f"/ask?c={c}").text
        assert Q1 not in page  # someone else's id opens nothing
        panel = env.client.get(h + f"/home?panel=othor&subject=ask&c={c}").text
        assert Q1 not in panel and "Open in full chat" not in panel
        # a question sent with the owner's id starts Ravi's own conversation
        mine = _c(_ask(env, h, "What should I look at first today?", c=c))
        assert mine != c
        tok = env.csrf(h + "/ask")
        r = env.client.post(h + f"/ask/{c}/delete", data={"csrf": tok}, follow_redirects=False)
        assert r.status_code == 404
        owners = {t.id: t for t in _threads(env)}
        assert owners[uuid.UUID(c)].deleted_at is None
        assert len(owners) == 2 and owners[uuid.UUID(mine)].user_id != owners[uuid.UUID(c)].user_id
