# SPDX-License-Identifier: Apache-2.0
"""The Business Model, goal and Questions chats on the one answer loop (Chat 2.0, 0.43, M43.5).

Each of those chats keeps its route, its thread (one per company) and its own drafting first
(part 1: goals by month, quarter or year, links between tables, redefinitions, answers in
words). When that drafts nothing (no set came back, or the Questions chat had no set to
reshape), the owner's line is offered to the loop (`othor.chat.turn.run`) with only that chat's
draft tools from the registry (`othor.chat.tools_registry.register_draft`): a goal for the goal
chat, any draft for the Business Model chat, an answer for the Questions chat. When a draft tool
takes the line, its card replaces the empty reply as a turn (Apply in place through POST
/othor/turn/apply; rule 6: nothing changes before it); else the chat's own reply stays.

No draft tool registered for a chat, or no model: nothing is offered (rule 8)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy.orm import Session

from othor.core.events import record_event
from othor.setup.models import ChatMessage, ChatThread

# the draft tools each chat hands to (None: every draft tool in the registry)
GOAL_TOOLS = frozenset({"draft_goal"})
QUESTION_TOOLS = frozenset({"answer_question"})


def allowed(subject: str) -> frozenset[str] | None:
    from othor.chat import goals

    if goals.is_subject(subject):
        return GOAL_TOOLS
    if subject == "questions":
        return QUESTION_TOOLS
    if subject == "ontology" or subject.startswith("ontology:"):
        return None
    return frozenset()


def tools_for(subject: str) -> set[str]:
    """The draft tools registered now that this chat hands its lines to."""
    from othor.chat import tools_registry as reg

    want = allowed(subject)
    drafts = {n for n in reg.names() if (t := reg.lookup(n)) is not None and t.kind == "draft"}
    return drafts if want is None else drafts & set(want)


def drafted_nothing(got: ChatMessage | None) -> bool:
    """The chat's own drafting came back without a set to apply."""
    return got is None or not (got.proposal or {}).get("items")


def try_draft(
    s: Session,
    gateway: Any,
    company: Any,
    settings: Any,
    t: ChatThread,
    text: str,
    *,
    actor: str,
    today: dt.date | None,
    replaces: ChatMessage | None = None,
) -> ChatMessage | None:
    """The line as a draft tool's card in this chat, or None (the chat's own reply stays).
    `replaces`: the chat's own empty reply to the line (its question is already stored); it
    goes when the card comes."""
    from othor import tools
    from othor.chat import service as chat
    from othor.chat import turn as turn_mod

    text = (text or "").strip()[:1000]
    names = tools_for(t.subject)
    if not text or not names or gateway is None:
        return None
    if not turn_mod._has_model(gateway, company.id):
        return None
    hist = chat._history(s, t)
    s.commit()  # the chat's thread first: the gateway logs each call in its own session
    ctx = tools.Ctx(s, settings, company, today)
    turn = turn_mod.run(ctx, gateway, text, actor=actor, history=hist, only=names)
    s.commit()  # the tools' audit events
    if turn.shape != "draft" or not turn.draft:
        return None
    if replaces is not None:
        s.delete(replaces)
    else:
        s.add(ChatMessage(thread_id=t.id, role="user", text=text))
    s.flush()
    new = ChatMessage(thread_id=t.id, role="ai", text=turn.text, proposal=turn.proposal())
    s.add(new)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="othor_chat.drafted",
        object_type="chat_thread",
        object_id=t.id,
        after={
            "subject": t.subject,
            "tools": [x.get("tool") for x in turn.trace],
            "kind": (turn.draft or {}).get("kind"),
        },
    )
    return new
