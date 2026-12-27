# SPDX-License-Identifier: Apache-2.0
"""The Ask Othor AI page (Chat 2.0, 0.43, M43.10b; docs/plans/chat-2.0.md 6d; previews 03–08,
13, 14): the person's conversations in a column (New conversation, search, Today / Yesterday /
Earlier, "Draft waiting"), and the chat at full width in a reading column.

States: first time (no conversations: the column's one line, the welcome, Try asking, Or ask me
to; no search, no groups, no phone History); nothing open (Your last conversation, Try asking);
a conversation from today (the box at its foot); an older one read-only "as it was then", with
Continue and Delete; just deleted (the Undo toast). Everything is the person's own: an id that
isn't theirs opens nothing."""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from othor.chat import history, suggest
from othor.chat import service as chat
from othor.core import fmt
from othor.core.paths import is_local
from othor.web.othor_chat_view import ask_message

FIRST_LINE = (
    "Your conversations will appear here. Each one keeps its answers and any drafts you "
    "haven't applied yet."
)


def _meta(at: dt.datetime, today: dt.date) -> tuple[str, str]:
    """(group, the row's time): 10:42 AM today; 19 Oct, 6:20 PM yesterday; 16 Oct before."""
    when = fmt.local(at)
    d = when.date()
    if d >= today:  # (a test clock behind the wall clock reads as today too)
        return "Today", fmt.time_hm(when.time())
    if d == today - dt.timedelta(days=1):
        return "Yesterday", f"{fmt.day_month(d)}, {fmt.time_hm(when.time())}"
    return "Earlier", fmt.day_month(d) if d.year == today.year else fmt.day_month_year(d)


def said(at: dt.datetime, today: dt.date) -> str:
    """When a conversation last moved, as the chat says it: 'Today, 10:42 AM IST', 'Yesterday,
    6:20 PM IST', '19 Oct, 6:20 PM IST'."""
    d = fmt.local(at).date()
    if d >= today:
        day = "Today"
    elif d == today - dt.timedelta(days=1):
        day = "Yesterday"
    else:
        day = fmt.day_month(d) if d.year == today.year else fmt.day_month_year(d)
    return f"{day}, {fmt.clock(at)}"


def groups(
    rows: list[history.Conversation], today: dt.date, on: Any = None, q: str = ""
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in rows:
        label, meta = _meta(c.last_at, today)
        if not out or out[-1]["label"] != label:
            out.append({"label": label, "rows": []})
        url = "/ask?" + urlencode({"c": str(c.id), **({"q": q} if q else {})})
        out[-1]["rows"].append(
            {
                "id": str(c.id),
                "title": c.title,
                "meta": meta,
                "waiting": c.waiting,
                "url": url,
                "on": on is not None and str(c.id) == str(on),
            }
        )
    return out


def _back(referer: str, host: str) -> str:
    """The phone's ← : the page the person came from on this site, else Home."""
    from urllib.parse import urlsplit

    u = urlsplit(referer or "")
    if u.netloc and u.netloc != host:
        return "/home"
    path = u.path or ""
    if not is_local(path) or path.startswith("/ask"):
        return "/home"
    return path + (f"?{u.query}" if u.query else "")


def page(
    s: Session,
    request: Any,
    *,
    user_id: Any,
    company: Any,
    today: dt.date,
    now: dt.datetime,
) -> dict[str, Any]:
    q = request.query_params
    search = str(q.get("q") or "").strip()
    rows = history.conversations(s, user_id, search)
    has_any = bool(rows) or history.any_for(s, user_id)
    t = history.own(s, user_id, q.get("c")) if q.get("c") else None
    current = None
    if t is not None:
        from othor.ontology import service

        v = service.current_number(s)
        msgs = [ask_message(m, now, v) for m in chat.messages(s, t)]
        last_at = history.last_message_at(s, t) or t.created_at
        old = fmt.local(last_at).date() < today
        read_only = old and q.get("go") != "1"
        when = said(last_at, today)
        current = {
            "id": str(t.id),
            "title": t.title or "Conversation",
            "sub": when if read_only else f"{when} · answers from last night's run",
            "band": f"{when} · as it was then; numbers are from that night's run",
            "read_only": read_only,
            "messages": msgs,
            "continue_url": f"/ask?c={t.id}&go=1",
            "delete_url": f"/ask/{t.id}/delete",
        }
    last = history.last(s, user_id) if t is None and has_any else None
    deleted = None
    if q.get("deleted"):
        gone = history.own(s, user_id, q.get("deleted"), deleted=True)
        if gone is not None and gone.deleted_at is not None:
            deleted = {"id": str(gone.id), "title": gone.title or "Conversation"}
    return {
        "first_time": not has_any,
        "first_line": FIRST_LINE,
        "q": search,
        "groups": groups(rows, today, t.id if t is not None else None, search),
        "waiting": any(r.waiting for r in rows) if not search else False,
        "current": current,
        "last": {"title": last.title, "url": f"/ask?c={last.id}&go=1"} if last else None,
        "suggestions": [q["text"] for q in suggest.worth_asking(s, today)]
        if current is None
        else [],
        "capabilities": [
            {"label": label, "text": text, "icon": icon}
            for label, text, icon in suggest.CAPABILITIES
        ]
        if not has_any
        else [],
        "company": company.name,
        "deleted": deleted,
        "back": _back(request.headers.get("referer", ""), request.headers.get("host", "")),
        "c": str(t.id) if t is not None and (current or {}).get("read_only") is False else "",
    }
