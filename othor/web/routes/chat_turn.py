# SPDX-License-Identifier: Apache-2.0
"""Chat 2.0 (0.43): Apply on a draft that a guided turn carries (the "not available yet" reply's
added breakdown, and any draft tool's card through `othor.chat.tools_registry.apply_draft`).
Posts in place and lands back where the chat was open; the card then reads Applied with the
Business Model version (rule 6: nothing changed before this click). Admins only."""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from othor.core.tenancy import Repo, tenant_scope
from othor.web.context import local_path, services
from othor.web.routes.pages import Owner, signed_in
from othor.web.security import check_csrf

router = APIRouter()
CSRF = [Depends(check_csrf)]


def _message(s: Any, o: Owner, mid: Any) -> Any:
    """Othor AI's message if the person may see it: in their own Ask conversation, or in one of
    the company's shared chats (Business Model, goals, Questions); else None."""
    from othor.setup.models import ChatMessage, ChatThread

    m = s.scalars(sa.select(ChatMessage).where(ChatMessage.id == mid)).first()
    if m is None or m.role != "ai":
        return None
    t = Repo(s).get(ChatThread, m.thread_id)
    if t is None or t.deleted_at is not None:
        return None
    if t.user_id is not None and t.user_id != o.viewer.id:
        return None
    return m


@router.get("/othor/turn/{message}", response_class=HTMLResponse)
def turn_poll(
    request: Request,
    message: str,
    here: str = "",
    page: str = "",
    o: Owner = Depends(signed_in),
) -> Response:
    """A running turn's message, polled each second (M43.7): its progress lines while it runs,
    then the answer in their place (the poll stops with it)."""
    from othor.web.othor_chat_view import ask_message
    from othor.web.templating import templates

    svc = services(request)
    try:
        mid = uuid.UUID(message)
    except ValueError:
        return HTMLResponse("", status_code=404)
    with svc.sf() as s, tenant_scope(o.company.id):
        m = _message(s, o, mid)
        if m is None:
            return HTMLResponse("", status_code=404)
        from othor.ontology import service

        shown = ask_message(m, svc.clock(), service.current_number(s))
        c = str(m.thread_id)
    p = {
        "subject": "ask",
        "c": c,
        "here": local_path(here, f"/ask?c={c}"),
        "page": page == "1",
    }
    return templates.TemplateResponse(
        request,
        "components/ask_poll.html",
        {"m": shown, "p": p, "csrf_token": getattr(request.state, "csrf", "")},
        headers={"Cache-Control": "no-store"},
    )


@router.post("/othor/turn/{message}/stop", dependencies=CSRF)
def stop_turn(
    request: Request,
    message: str,
    back: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    """Stop (0.43.3): a turn still running is set aside in place ("Stopped.", with Ask it
    again); whatever it finishes later is not shown. The person's own conversation only."""
    from othor.chat import ask

    svc = services(request)
    dest = local_path(back, "/home?panel=othor&subject=ask")
    try:
        mid = uuid.UUID(message)
    except ValueError:
        return RedirectResponse(dest, 303)
    with svc.sf() as s, tenant_scope(o.company.id):
        m = _message(s, o, mid)
        if m is not None and ask.stop(s, m.id):
            s.commit()
    return RedirectResponse(dest, 303)


@router.post("/othor/turn/apply", dependencies=CSRF)
def apply_turn(
    request: Request,
    message: str = Form(""),
    back: str = Form(""),
    c: str = Form(""),  # the conversation (part 3's per-person threads); must hold the message
    o: Owner = Depends(signed_in),
) -> Response:
    from othor.chat import tools_registry as reg

    svc = services(request)
    dest = local_path(back, "/home?panel=othor&subject=ask")
    try:
        mid = uuid.UUID(message)
    except ValueError:
        return RedirectResponse(dest, 303)
    member = o.viewer.is_member and not o.viewer.previewing
    if not o.viewer.is_admin and not member:
        return RedirectResponse(dest, 303)
    with svc.sf() as s, tenant_scope(o.company.id):
        m = _message(s, o, mid)  # the person's own conversation, or a shared chat
        p = dict((m.proposal if m is not None else None) or {})
        if m is None or p.get("kind") != "turn" or not p.get("draft") or p.get("applied"):
            return RedirectResponse(dest, 303)
        if c and str(m.thread_id) != c:
            return RedirectResponse(dest, 303)
        if member:  # Members 2.0: a member's Apply sends it to the admins' To review
            from othor.chat import from_member

            if p["draft"].get("state") == "sent" or not from_member.may_suggest(o.viewer.scope):
                return RedirectResponse(dest, 303)
            if from_member.send(
                s, p["draft"], user_id=o.viewer.id, name=o.viewer.name, message_id=m.id
            ):
                p["draft"] = {**p["draft"], "state": "sent"}
                m.proposal = p
            s.commit()
            return RedirectResponse(dest, 303)
        try:
            v = reg.apply_draft(s, o.company, p["draft"], actor=str(o.viewer.id))
        except reg.Refused as e:
            if str(e) == reg.CHANGED:  # the stored draft is stale: said in place, not applied
                p["draft"] = {**p["draft"], "state": "stale", "ok": False, "why": reg.CHANGED}
                m.proposal = p
                s.commit()
            return RedirectResponse(dest, 303)
        from othor.ontology import service

        number = v.number if v is not None else service.current_number(s)
        answered = [
            str(q)
            for card in p.get("cards") or []
            if card.get("tool") == "answer_question"
            for q in (card.get("data") or {}).get("questions") or []
        ]
        if answered:  # Home's questions it answered leave Home; their checks run from tonight
            from othor.chat import questions

            questions.close_answered(
                s, answered, version=number, actor=str(o.viewer.id), now=svc.clock()
            )
        p["applied"] = {
            "version": number,
            "by": o.viewer.name,
        }
        p["draft"] = {**p["draft"], "state": "applied"}
        m.proposal = p
        m.applied = True
        s.commit()
    return RedirectResponse(dest, 303)
