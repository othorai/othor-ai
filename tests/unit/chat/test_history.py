# SPDX-License-Identifier: Apache-2.0
"""Ask Othor AI's conversations (Chat 2.0, 0.43, M43.10): many per person, each person sees only
their own, titled by code from the first question, searched by words over titles and the
person's own questions, soft deleted with Undo and purged 30 days later; the Questions and
Business Model threads stay one per company. On SQLite and Postgres."""

from __future__ import annotations

import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor import retention
from othor.chat import history
from othor.chat import service as chat
from othor.core.models import AppUser, Membership
from othor.core.tenancy import system_scope, tenant_scope
from othor.setup.models import ChatMessage, ChatThread

NOW = dt.datetime(2026, 11, 30, 5, 0, tzinfo=dt.UTC)


def _people(sf: sessionmaker[Session], cid: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    with sf() as s, system_scope("test"):
        a = s.scalars(sa.select(Membership.user_id).where(Membership.company_id == cid)).one()
        b = AppUser(email="ravi@indigothread.example", name="Ravi")
        s.add(b)
        s.flush()
        s.add(Membership(company_id=cid, workspace_id=cid, user_id=b.id, role="admin"))
        s.commit()
        return a, b.id


def _ask(s: Session, uid: uuid.UUID, text: str, answer: str = "Here's what I found.") -> ChatThread:
    t = history.new(s, uid, text)
    s.add(ChatMessage(thread_id=t.id, role="user", text=text))
    s.add(ChatMessage(thread_id=t.id, role="ai", text=answer, proposal={"kind": "answer"}))
    s.flush()
    return t


def test_titles_are_made_by_code_from_the_first_question() -> None:
    assert history.title_from("Why are 12 active customers not invoicing?") == (
        "Why are 12 active customers not invoicing?"
    )
    assert history.title_from("\n  How did October go?\nAnd West?") == "How did October go?"
    long = "Which of my customers " + "really " * 20 + "matter?"
    got = history.title_from(long)
    assert got.endswith("…") and len(got) <= history.TITLE_WIDTH and " really" in got
    assert history.title_from("x" * 200).endswith("…")
    assert history.title_from("   ") == "Conversation"


def test_each_person_sees_only_their_own(session_factory, two_companies) -> None:
    cid, other = two_companies
    a, b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        mine = _ask(s, a, "Who holds most of the order book?")
        _ask(s, a, "How did October go?")
        theirs = _ask(s, b, "What should I look at first today?")
        s.commit()
        assert {c.title for c in history.conversations(s, a)} == {
            "How did October go?",
            "Who holds most of the order book?",
        }
        assert [c.id for c in history.conversations(s, b)] == [theirs.id]
        assert history.own(s, b, mine.id) is None  # an admin can't open the owner's
        assert history.own(s, a, mine.id) is not None
        assert history.own(s, a, "not-an-id") is None
        # a question with someone else's conversation id starts the person's own
        t = history.for_question(s, b, mine.id, "And West?")
        assert t.id != mine.id and t.user_id == b
    with session_factory() as s, tenant_scope(other):
        assert history.conversations(s, a) == []  # another company: nothing


def test_newest_first_and_search_by_words(session_factory, two_companies) -> None:
    cid, _ = two_companies
    a, b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        old = _ask(s, a, "Who holds most of the order book?", answer="Four customers hold freight.")
        new = _ask(s, a, "Why did freight stop following dispatch?")
        s.add(ChatMessage(thread_id=old.id, role="user", text="And which carriers moved?"))
        _ask(s, b, "Freight by carrier?")  # someone else's: never found
        s.flush()
        for m in s.scalars(sa.select(ChatMessage).where(ChatMessage.thread_id == old.id)):
            m.created_at = NOW - dt.timedelta(days=2)
        s.commit()
        assert [c.id for c in history.conversations(s, a)] == [new.id, old.id]
        assert history.last(s, a).id == new.id  # type: ignore[union-attr]
        assert [c.id for c in history.conversations(s, a, "freight")] == [new.id]  # not AI text
        assert [c.id for c in history.conversations(s, a, "CARRIERS")] == [old.id]  # own question
        assert [c.id for c in history.conversations(s, a, "order book")] == [old.id]
        assert history.conversations(s, a, "order freight") == []  # every word
        assert history.conversations(s, a, "100%_") == []  # a pattern is a word, not a wildcard


def test_a_waiting_draft_is_marked(session_factory, two_companies) -> None:
    cid, _ = two_companies
    a, _b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        t = _ask(s, a, "Tell me if that goes above 12.")
        s.add(
            ChatMessage(
                thread_id=t.id,
                role="ai",
                text="Here's a watch for it.",
                proposal={"kind": "answer", "draft": {"state": "waiting", "kind": "watch"}},
            )
        )
        plain = _ask(s, a, "How did October go?")
        s.commit()
        got = {c.id: c.waiting for c in history.conversations(s, a)}
        assert got == {t.id: True, plain.id: False}
        m = s.scalars(
            sa.select(ChatMessage).where(ChatMessage.text == "Here's a watch for it.")
        ).one()
        m.proposal = {**m.proposal, "draft": {"state": "applied"}}
        s.commit()
        assert not any(c.waiting for c in history.conversations(s, a))


def test_soft_delete_undo_and_the_30_day_purge(session_factory, two_companies) -> None:
    cid, _ = two_companies
    a, _b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        t = _ask(s, a, "How did October go?")
        keep = _ask(s, a, "Who holds most of the order book?")
        history.delete(s, t, now=NOW, actor=str(a))
        s.commit()
        assert [c.id for c in history.conversations(s, a)] == [keep.id]
        assert history.own(s, a, t.id) is None and history.own(s, a, t.id, deleted=True)
        history.restore(s, t, actor=str(a))
        s.commit()
        assert len(history.conversations(s, a)) == 2
        history.delete(s, t, now=NOW, actor=str(a))
        s.commit()
        tid, kid = t.id, keep.id
    with session_factory() as s, system_scope("test"):
        assert retention.clean(s, NOW + dt.timedelta(days=29))["conversations"] == 0
        assert retention.clean(s, NOW + dt.timedelta(days=31))["conversations"] == 1
        s.commit()
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(ChatThread).where(ChatThread.id == tid))
            == 0
        )
        left = s.scalar(
            sa.select(sa.func.count()).select_from(ChatMessage).where(ChatMessage.thread_id == tid)
        )
        assert left == 0
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(ChatThread).where(ChatThread.id == kid))
            == 1
        )


def test_company_threads_stay_one_per_company(session_factory, two_companies) -> None:
    cid, _ = two_companies
    a, _b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        mine = _ask(s, a, "How did October go?")
        q = chat.thread(s, "questions")
        assert chat.thread(s, "questions").id == q.id and q.user_id is None
        shared = chat.thread(s, "ask")  # the old shared Ask (no person): never a person's own
        assert shared.id != mine.id and shared.user_id is None


def test_an_erased_person_takes_their_conversations(session_factory, two_companies) -> None:
    from othor import people

    cid, _ = two_companies
    a, b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        _ask(s, b, "What should I look at first today?")
        _ask(s, a, "How did October go?")
        s.commit()
    with session_factory() as s, system_scope("test"):
        held = people.held(s, "ravi@indigothread.example")
        assert held["conversations"] == [{"company": "indigothread", "count": 1}]
        done = people.erase(s, "ravi@indigothread.example", now=NOW)
        s.commit()
        assert done["conversations"] == 1
    with session_factory() as s, tenant_scope(cid):
        assert history.conversations(s, b) == [] and len(history.conversations(s, a)) == 1


def test_othor_ais_own_questions_get_short_distinct_titles(session_factory, two_companies) -> None:
    """#263 (0.46): four chats from the same pill read the same in Recent; now each of Othor
    AI's own questions is titled "<the finding, short> · <what's asked>", numbered when the
    person already has one so titled. Code's words only."""
    q = "14 customers still marked active haven’t invoiced in 90+ days: what’s behind it?"
    got = history.title_from(q)
    assert got == "14 customers still marked… · what’s behind it"
    assert len(got) < len(q)
    worry = history.title_from("South fell ₹1.4 Cr; West’s rise hid it: should I worry?")
    assert worry == "South fell ₹1.4 Cr; West’s… · should I worry"
    cid, _ = two_companies
    a, _b = _people(session_factory, cid)
    with session_factory() as s, tenant_scope(cid):
        titles = [_ask(s, a, q).title for _ in range(3)]
        s.commit()
    assert titles == [got, f"{got} (2)", f"{got} (3)"]
