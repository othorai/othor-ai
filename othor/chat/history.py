# SPDX-License-Identifier: Apache-2.0
"""Ask Othor AI's conversations (Chat 2.0, 0.43, M43.10; docs/plans/chat-2.0.md 6c, 6d).

Each person keeps many "ask" threads of their own (`ChatThread.user_id`); nobody else sees them,
admins included (open question 14). A conversation's title is made by code from its first
question (the first line, shortened at a word; one of Othor AI's own questions about a finding
as "<the finding> · <what's asked>", numbered when the person already has one so titled, #263;
never a model's words). Search is by words over
the titles and the person's own questions, in the database (no extra service). Delete is soft
(`deleted_at`), with Undo; a job purges soft-deleted conversations 30 days later. The questions,
the answers as shown, their cards and draft states are stored; never a source row.

The Questions and Business Model chats stay one thread per company (`othor.chat.service`)."""

from __future__ import annotations

import datetime as dt
import textwrap
import uuid
from dataclasses import dataclass
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.events import record_event
from othor.setup.models import ChatMessage, ChatThread

PURPOSE, SUBJECT = "othor", "ask"
TITLE_WIDTH = 80
KEEP_DELETED = dt.timedelta(days=30)  # docs/security.md: soft-deleted conversations, then purged
SEARCH_WORDS = 6


# #263 (0.46): Othor AI's own questions ("<a finding's title>: what's behind it?") make the title
# the finding, shortened, and what is asked about it; the same title twice gets a number
SUBJECT_WIDTH = 30
ASKED = {"what's behind it?": "what’s behind it", "should i worry?": "should I worry"}


def _short(line: str, width: int) -> str:
    short = textwrap.shorten(line, width=width, placeholder="…")
    if short != "…":
        return short
    # one word longer than the title: cut inside it
    return textwrap.wrap(line, width=width - 1, break_long_words=True)[0] + "…"


def title_from(text: str) -> str:
    """The conversation's title from its first question: the first line, shortened at a word;
    one of Othor AI's own questions about a finding reads "<the finding, short> · <what's asked>"
    (#263). Code's words only, never a model's."""
    line = next((x.strip() for x in str(text or "").splitlines() if x.strip()), "")
    if not line:
        return "Conversation"
    low = line.replace("’", "'").lower()
    for end, said in ASKED.items():
        if low.endswith(": " + end) and len(line) > len(end) + 2:
            subject = line[: -(len(end) + 2)].strip().rstrip(".")
            return f"{_short(subject, SUBJECT_WIDTH)} · {said}"
    return _short(line, TITLE_WIDTH)


def distinct(s: Session, user_id: Any, title: str) -> str:
    """The title, numbered when the person already has a conversation with it ("… (2)"), so
    Recent never lists two the same (#263)."""
    uid = _uid(user_id)
    if uid is None:
        return title
    taken = set(
        s.scalars(
            sa.select(ChatThread.title).where(
                _mine(uid), ChatThread.deleted_at.is_(None), ChatThread.title.like(f"{title[:60]}%")
            )
        )
    )
    if title not in taken:
        return title
    n = 2
    while f"{title} ({n})" in taken:
        n += 1
    return f"{title} ({n})"


def _uid(v: Any) -> uuid.UUID | None:
    if isinstance(v, uuid.UUID):
        return v
    try:
        return uuid.UUID(str(v))
    except (TypeError, ValueError):
        return None


def _mine(user_id: uuid.UUID) -> Any:
    return sa.and_(
        ChatThread.purpose == PURPOSE,
        ChatThread.subject == SUBJECT,
        ChatThread.user_id == user_id,
    )


def own(s: Session, user_id: Any, thread_id: Any, *, deleted: bool = False) -> ChatThread | None:
    """The person's own conversation by id; None for anyone else's, a deleted one (unless
    `deleted`), or an id that isn't one."""
    uid, tid = _uid(user_id), _uid(thread_id)
    if uid is None or tid is None:
        return None
    q = sa.select(ChatThread).where(_mine(uid), ChatThread.id == tid)
    if not deleted:
        q = q.where(ChatThread.deleted_at.is_(None))
    return s.scalars(q).first()


def new(s: Session, user_id: Any, first: str) -> ChatThread:
    """A new conversation for this person, titled from its first question."""
    t = ChatThread(
        purpose=PURPOSE,
        subject=SUBJECT,
        status="open",
        user_id=_uid(user_id),
        title=distinct(s, user_id, title_from(first)),
    )
    s.add(t)
    s.flush()
    return t


def for_question(s: Session, user_id: Any, thread_id: Any, text: str) -> ChatThread:
    """Where a question goes: the person's open conversation, else a new one."""
    return own(s, user_id, thread_id) or new(s, user_id, text)


def draft_moved(d: dict[str, Any], version: int) -> bool:
    """A waiting draft checked against an older Business Model than `version` (Apply would
    refuse it: "This has changed since; ask again")."""
    if str(d.get("state") or "waiting") != "waiting" or d.get("version") is None:
        return False
    try:
        return int(d["version"]) != int(version)
    except (TypeError, ValueError):
        return False


def is_waiting(m: ChatMessage, version: int | None = None) -> bool:
    """Othor AI's message holds a draft not yet applied: a set of items (today's chats) or a
    `draft` (Chat 2.0's answer cards: `proposal["draft"] = {"state": "waiting", …}` until
    applied). With `version` (the Business Model's now), a draft that has moved on since no
    longer counts: it can't be applied."""
    p = m.proposal or {}
    if m.role != "ai" or m.applied or p.get("superseded"):
        return False
    d = p.get("draft")
    if isinstance(d, dict):
        if version is not None and draft_moved(d, version):
            return False
        return str(d.get("state") or "waiting") == "waiting"
    return bool(p.get("items"))


@dataclass(frozen=True)
class Conversation:
    id: uuid.UUID
    title: str
    started: dt.datetime
    last_at: dt.datetime
    waiting: bool


def _last_at() -> Any:
    return (
        sa.select(
            ChatMessage.thread_id.label("tid"),
            sa.func.max(ChatMessage.created_at).label("last_at"),
        )
        .group_by(ChatMessage.thread_id)
        .subquery()
    )


def _words(q: str) -> list[str]:
    out: list[str] = []
    for w in str(q or "").lower().split():
        w = w.strip(".,;:!?\"'()")
        if w and w not in out:
            out.append(w)
        if len(out) == SEARCH_WORDS:
            break
    return out


def _like(word: str) -> str:
    esc = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def conversations(s: Session, user_id: Any, q: str = "", limit: int = 200) -> list[Conversation]:
    """The person's conversations, newest first; with `q`, those whose title or one of the
    person's own questions holds every word."""
    uid = _uid(user_id)
    if uid is None:
        return []
    last = _last_at()
    query = (
        sa.select(ChatThread, last.c.last_at)
        .join(last, last.c.tid == ChatThread.id)
        .where(_mine(uid), ChatThread.deleted_at.is_(None))
    )
    for w in _words(q):
        pat = _like(w)
        asked = sa.select(ChatMessage.id).where(
            ChatMessage.thread_id == ChatThread.id,
            ChatMessage.role == "user",
            sa.func.lower(ChatMessage.text).like(pat, escape="\\"),
        )
        query = query.where(
            sa.or_(sa.func.lower(ChatThread.title).like(pat, escape="\\"), asked.exists())
        )
    rows = s.execute(query.order_by(last.c.last_at.desc(), ChatThread.id).limit(limit)).all()
    waiting = waiting_ids(s, [t.id for t, _ in rows])
    return [
        Conversation(t.id, t.title or "Conversation", t.created_at, at, t.id in waiting)
        for t, at in rows
    ]


def waiting_ids(s: Session, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """The conversations among `ids` holding a draft not yet applied."""
    if not ids:
        return set()
    from othor.ontology import service

    v = service.current_number(s)
    msgs = s.scalars(
        sa.select(ChatMessage).where(
            ChatMessage.thread_id.in_(ids), ChatMessage.role == "ai", ChatMessage.applied.is_(False)
        )
    )
    return {m.thread_id for m in msgs if is_waiting(m, v)}


def any_for(s: Session, user_id: Any) -> bool:
    uid = _uid(user_id)
    if uid is None:
        return False
    return (
        s.scalars(
            sa.select(ChatThread.id)
            .where(_mine(uid), ChatThread.deleted_at.is_(None))
            .where(sa.exists().where(ChatMessage.thread_id == ChatThread.id))
            .limit(1)
        ).first()
        is not None
    )


def last(s: Session, user_id: Any) -> Conversation | None:
    got = conversations(s, user_id, limit=1)
    return got[0] if got else None


def last_message_at(s: Session, t: ChatThread) -> dt.datetime | None:
    return s.scalar(
        sa.select(sa.func.max(ChatMessage.created_at)).where(ChatMessage.thread_id == t.id)
    )


def delete(s: Session, t: ChatThread, *, now: dt.datetime, actor: str) -> None:
    """Soft delete (Undo for a few seconds; purged after 30 days)."""
    t.deleted_at = now
    record_event(
        s,
        actor=actor,
        action="ask.conversation_deleted",
        object_type="chat_thread",
        object_id=t.id,
        after={"deleted_at": now.isoformat()},
    )


def restore(s: Session, t: ChatThread, *, actor: str) -> None:
    before = t.deleted_at
    t.deleted_at = None
    record_event(
        s,
        actor=actor,
        action="ask.conversation_restored",
        object_type="chat_thread",
        object_id=t.id,
        before={"deleted_at": before.isoformat() if before else None},
    )


def _tables() -> tuple[sa.Table, sa.Table]:
    return cast(sa.Table, ChatThread.__table__), cast(sa.Table, ChatMessage.__table__)


def purge(s: Session, now: dt.datetime) -> int:
    """Remove conversations soft-deleted more than 30 days ago, with their messages, in every
    company (the daily retention pass, `othor.retention`, system scope; its event carries the
    count). Returns how many went."""
    th, msg = _tables()
    cut = now - KEEP_DELETED
    ids = [
        r[0]
        for r in s.execute(
            sa.select(th.c.id).where(th.c.deleted_at.is_not(None), th.c.deleted_at < cut)
        )
    ]
    if not ids:
        return 0
    s.execute(sa.delete(msg).where(msg.c.thread_id.in_(ids)))
    s.execute(sa.delete(th).where(th.c.id.in_(ids)))
    return len(ids)


def forget_person(s: Session, user_id: Any) -> int:
    """A person erased (`othor.people.erase`, a platform action outside any one company): their
    conversations go at once, with their messages, in every company. Returns how many went."""
    uid = _uid(user_id)
    if uid is None:
        return 0
    th, msg = _tables()
    ids = [r[0] for r in s.execute(sa.select(th.c.id).where(th.c.user_id == uid))]
    if not ids:
        return 0
    s.execute(sa.delete(msg).where(msg.c.thread_id.in_(ids)))
    s.execute(sa.delete(th).where(th.c.id.in_(ids)))
    return len(ids)
