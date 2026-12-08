# SPDX-License-Identifier: Apache-2.0
"""The Othor AI chat panel's view (Chat 1.0, design/questions-chat/): the thread's messages,
Othor AI's set as numbered items (status badge, the pick with its source tag, other choices, what
it does), Apply N and Suggest edits, the reply box once asked for. Opened in place on any page by
`?panel=othor&subject=…` (as Contact us is)."""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import urlencode

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.chat import pending
from othor.chat import service as chat
from othor.core import fmt, plugins
from othor.core.numbers import N
from othor.web import chat_cards_view

BADGE = {
    "pick": ("My suggestion", "pick"),
    "needs_you": ("Needs you", "needs"),
    "changed": ("Changed", "changed"),
    "skipped": ("Skipped", "skipped"),
}
TITLE = {"questions": "Questions for you", "ask": "Ask Othor AI"}


def _source_names(s: Session) -> dict[str, str]:
    """A source's plain name (its display name once it has one, M26.3), by its name."""
    from othor.connectors.models import Source

    out: dict[str, str] = {}
    for src in s.scalars(sa.select(Source)):
        out[src.name] = getattr(src, "display_name", None) or src.name
    return out


def _tag(tag: dict[str, str] | None, names: dict[str, str]) -> dict[str, str] | None:
    if not tag:
        return None
    plain = names.get(tag["source"], tag["source"])
    return {
        "plain": plain,
        "source": tag["source"],
        "table": tag["table"],
        "same": plain == tag["source"],
    }


def _card(c: dict[str, Any] | None) -> dict[str, Any] | None:
    if not c:
        return None
    pv = c.get("provenance") or {}
    where = []
    if pv.get("run_date"):
        try:
            night = fmt.day_month_year(dt.date.fromisoformat(str(pv["run_date"])))
        except ValueError:
            night = str(pv["run_date"])
        where.append(f"From the night of {night}")
    if pv.get("version"):
        where.append(f"Business Model v{pv['version']}")
    if pv.get("spec"):
        where.append(f"spec {pv['spec']}")
    return {
        "title": c.get("title") or "",
        "facts": [tuple(f) for f in c.get("facts") or []],
        "lines": list(c.get("lines") or []),
        "where": " · ".join(where),
        "tool": c.get("tool") or "",
        # 2.1: one-click actions, only to the app's own routes
        "actions": [
            a
            for a in c.get("actions") or []
            if isinstance(a, dict) and str(a.get("url") or "").startswith("/")
        ],
    }


def _stored_card(c: Any) -> dict[str, Any] | None:
    """0.43.2: an answer's stored card as it reads now (`othor.chat.stored`): a raw comparison
    as its words, "1 month", and none when it only says there's nothing or has a title alone."""
    from othor.chat import stored

    if not isinstance(c, dict):
        return None
    got = stored.shown([c])
    return got[0] if got else None


def _preview_url(item_id: str, o: dict[str, Any], limit: int = 6) -> str:
    """Where a choice's real rows are read from, live (M26.3); "" when there's nothing to read."""
    if not o.get("preview"):
        return ""
    q = {"item": item_id, "option": o["key"], **({"limit": str(limit)} if limit != 6 else {})}
    return "/othor/preview?" + urlencode(q)


def reply_label(label: str, names: dict[str, str]) -> str:
    """#217: "Sales database is right", never "sales_dw is right"; the key stays the reply."""
    from othor.connectors import naming

    return naming.reply_label(label, names)


def _items(
    raw: list[dict[str, Any]], names: dict[str, str], subject: str = "", focus: str = ""
) -> list[dict[str, Any]]:
    """`focus`: the detail view of one question (0.26.2): only it, with up to 8 rows."""
    out = []
    lim = 8 if focus else 6
    for n, i in enumerate(raw, start=1):
        if focus and i["id"] != focus:
            continue
        opts = i.get("options") or []
        chosen = next((o for o in opts if o.get("key") == i.get("choice")), None)
        label, cls = BADGE.get(i.get("status", ""), ("", ""))
        # 0.28: a goal card's options are whole goals; the parts the owner left out suggested
        whole = i.get("kind") == "change" and any(o.get("change") for o in opts)
        if i.get("kind") == "change" and i.get("status") == "pick":
            label = "Draft"  # the owner's own words, drafted: not Othor AI's pick
            if whole and chosen is not None and chosen.get("note"):
                label = BADGE["pick"][0]  # parts of it are Othor AI's suggestion
        out.append(
            {
                "n": n,
                "id": i["id"],
                "text": i["text"],
                "badge": label,
                "badge_class": cls,
                "pick": (
                    {
                        "label": reply_label(chosen["label"], names),
                        "tag": _tag(chosen.get("tag"), names),
                        "preview": _preview_url(i["id"], chosen, lim),
                    }
                    if chosen
                    else None
                ),
                "answer": i.get("answer"),
                "others": [
                    {
                        "key": o["key"],
                        "label": reply_label(o["label"], names),
                        "note": o.get("note") or "",
                        "tag": _tag(o.get("tag"), names),
                        "preview": _preview_url(i["id"], o, lim),
                    }
                    for o in opts
                    if o.get("key") != i.get("choice")
                ],
                "free_text": i.get("answer_type") == "free_text",
                "effect": i.get("effect") or "",
                "why_not": i.get("why_not") or "",
                # 0.43 (#204): the one missing fact, asked with chips built by code
                "ask": i.get("ask") or None,
                "evidence_url": (
                    "/othor/preview?"
                    + urlencode({"item": i["id"], "rows": "1", **({"limit": "8"} if focus else {})})
                    if i.get("evidence")
                    else ""
                ),
                "status": i.get("status"),
                # a Business Model change (M26.4): the line before and after, its effect lines
                "change": i.get("kind") == "change",
                "before": i.get("before") or "",
                "after": (chosen["label"] if whole and chosen else i.get("after")) or "",
                "pick_note": (chosen.get("note") or "") if whole and chosen else "",
                "lines": list(i.get("lines") or []),
                # #178: a goal's name that follows its new target, a line the owner can untick
                "rename": _name_line(i),
                "keep_name": bool(i.get("keep_name")),
                "values_url": (
                    "/othor/preview?" + urlencode({"subject": subject, "item": i["id"]})
                    if i.get("kind") == "change" and i.get("high_impact") and subject
                    else ""
                ),
            }
        )
    return out


def _name_line(i: dict[str, Any]) -> str:
    from othor.chat import pending
    from othor.ontology.goal_names import name_line

    r = pending.renaming(i)
    return name_line(r["from"], r["to"]) if r else ""


def prop_items(m: Any) -> list[dict[str, Any]]:
    return list((m.proposal or {}).get("items") or [])


COUNT_WORDS = ("", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")


def change_lead(text: str, items: list[dict[str, Any]]) -> str:
    """0.43.3: "Here are the 2 changes I'd make." says what changes, from the drafted items
    themselves ("Two changes: add Rebates, and change Net revenue."); code's words, no figure
    beyond the count. Any other sentence stays as it is."""
    n = len(items)
    if n < 2 or text.strip() != f"Here are the {n} changes I'd make.":
        return text
    parts = []
    for i in items:
        verb = str(i.get("text") or "").split(" · ", 1)[0].strip().lower() or "change"
        name = str(i.get("after") or i.get("before") or "").strip().rstrip(".")
        if not name or len(name) > 60:  # a whole Business Model line: the verb and its section
            section = str(i.get("text") or "").split(" · ", 1)[-1].strip().lower()
            name = f"one of your {section}" if section else "one line"
        parts.append(f"{verb} {name}")
    head = COUNT_WORDS[n] if n < len(COUNT_WORDS) else N.show(N.count(n))
    body = ", ".join(parts[:-1]) + f", and {parts[-1]}" if n > 2 else " and ".join(parts)
    return f"{head} changes: {body}."


def as_stored_now(p: dict[str, Any], version: int | None) -> dict[str, Any]:
    """A stored draft still waiting, checked against the Business Model as it is now: one that
    has moved on since reads "This has changed since; ask again", without Apply (plan 6c)."""
    from othor.chat import history
    from othor.chat import tools_registry as reg

    d = p.get("draft")
    if version is None or not isinstance(d, dict) or not history.draft_moved(d, version):
        return p
    return {**p, "draft": {**d, "state": "stale", "ok": False, "why": reg.CHANGED}}


def _as_turn(m: Any, p: dict[str, Any]) -> dict[str, Any]:
    """An answer stored before Chat 2.0 (Ask v0.1, kind "answer": its words and one card) as a
    turn, so an older conversation reads in the same answer anatomy."""
    card = p.get("card")
    return {
        "kind": "turn",
        "shape": "answer" if card else "cant",
        "lead": str(m.text or ""),
        "cards": [card] if isinstance(card, dict) else [],
        "chips": [],
    }


def ask_message(
    m: Any,
    now: dt.datetime | None = None,
    version: int | None = None,
    seen: set[str] | None = None,
) -> dict[str, Any]:
    """One message of an Ask conversation as the panel and the Ask page show it (0.43). `kind`
    and the stored `proposal` travel with it; `answer` is the answer anatomy (0.43.2,
    `chat_cards_view.answer`), `seen` the cards shown earlier in the conversation."""
    from othor.chat import turn_job

    p = dict(m.proposal or {})
    if not m.applied:
        p = as_stored_now(p, version)
    kind = str(p.get("kind") or "")
    if kind == "pending" and turn_job.is_lost(p, now):
        kind = "lost"
    lines = [x for x in p.get("progress") or [] if isinstance(x, list) and len(x) == 2]
    shown = None
    if m.role == "ai" and kind in ("turn", "answer"):
        shown = chat_cards_view.answer(p if kind == "turn" else _as_turn(m, p), m.id, seen)
    return {
        "id": str(m.id),
        "answer": shown,
        # a turn still running: the one line it is on (0.43.2: one line, changed in place)
        "working": (lines[-1][0] if lines else "Reading last night's results…")
        if kind == "pending"
        else "",
        # a turn still running (M43.7): the steps done, then the one under way
        "progress": {"done": [x[1] for x in lines[:-1]], "doing": lines[-1][0] if lines else ""}
        if kind == "pending"
        else None,
        "question": str(p.get("question") or "") if kind in ("lost", "stopped") else "",
        "steps": [str(x) for x in p.get("steps") or []] if kind == "turn" else [],
        "role": m.role,
        "text": m.text,
        "kind": kind,
        "proposal": p,
        "rows": [],
        "applied": [{**a, "effect": a.get("effect") or ""} for a in (p.get("applied") or [])]
        if kind == "applied"
        else [],
        "buttons": False,
        "card": _card(_stored_card(p.get("card"))) if kind == "answer" else None,
        "to_change": bool(p.get("change")),
        "intel": [],
        "current": False,
        "at": fmt.said_at(m.created_at, now) if m.created_at else "",
    }


# the quick panel's "On this page: …" chip (0.43): the menu's own names for its pages
PAGES = (
    ("/home", "Home"),
    ("/action-plan", "Action plan"),
    ("/brief", "Morning Brief"),
    ("/sweep", "Sweep"),
    ("/ontology", "Business Model"),
    ("/sources", "Data sources"),
    ("/usage", "AI usage"),
    ("/audit", "Audit log"),
    ("/settings", "Settings"),
)


def page_name(path: str) -> str:
    """The page a path is on, as the side menu names it ("" for one it doesn't list, and for the
    Ask page itself). The longest matching menu address wins; a plug-in's items count too."""
    found = [(href, label) for href, label in PAGES]
    found += [(n.href.split("?", 1)[0], n.label) for n in plugins.nav_all()]
    best = ""
    name = ""
    for href, label in found:
        if not href.startswith("/") or href in ("/", "/ask"):
            continue
        if (path == href or path.startswith(href.rstrip("/") + "/")) and len(href) > len(best):
            best, name = href, label
    return name


def _page_base(request: Any) -> str:
    """The page the panel opened on, without the panel's own parameters."""
    rest = [
        (k, v)
        for k, v in request.query_params.multi_items()
        if k not in ("panel", "subject", "edit", "item", "say", "c", "recent", "rq")
    ]
    return str(request.url.path) + ("?" + urlencode(rest) if rest else "")


def recent_groups(
    rows: list[Any], today: dt.date, here: str, on: Any = None
) -> list[dict[str, Any]]:
    """Your chats, one line each under Today / Earlier (owner, 1 Dec 2026: no dot, no time)."""
    out: list[dict[str, Any]] = []
    for c in rows:
        label = "Today" if fmt.local(c.last_at).date() >= today else "Earlier"
        if not out or out[-1]["label"] != label:
            out.append({"label": label, "rows": []})
        out[-1]["rows"].append(
            {
                "id": str(c.id),
                "title": c.title or "Conversation",
                "url": f"{here}&c={c.id}",
                "on": on is not None and str(c.id) == str(on),
            }
        )
    return out


def worth_asking(s: Session, today: dt.date) -> list[dict[str, str]]:
    """ "From last night, worth asking": four questions the chat can answer, each with a quiet
    line, all built by code from last night's results (`othor.chat.suggest`)."""
    from othor.briefs.shown_issue import source_names
    from othor.chat import suggest
    from othor.connectors import naming
    from othor.core.tenancy import current_company_id

    # #217 (3 Dec 2026): a finding's stored line names a source by its key ("in sales_dw_demo");
    # the owner reads the source's plain name
    names = source_names(s, current_company_id())
    return [
        {k: naming.shown(v, names) if k in ("text", "line") else v for k, v in dict(x).items()}
        for x in suggest.worth_asking(s, today)
    ][:4]


def ask_panel(
    s: Session,
    request: Any,
    *,
    user_id: Any,
    today: dt.date,
    now: dt.datetime | None = None,
    company: Any = None,
) -> dict[str, Any]:
    """The side panel's Ask (0.43.2, owner 1 Dec 2026; previews chat-premium 19, 20): the one
    place the chat lives. Three views in the one 440 px panel: a new chat (the heading, the
    typing box, four questions from last night), a conversation of the person's own (`?c=`, the
    box at its foot), and Recent (`?recent=1`: New chat, search, Today / Earlier). Recent is in
    the header once the person has any chat."""
    from othor.chat import history

    base = _page_base(request)
    sep = "&" if "?" in base else "?"
    here = f"{base}{sep}panel=othor&subject=ask"
    q = request.query_params
    c = str(q.get("c") or "")
    t = history.own(s, user_id, c) if c else None
    from othor.ontology import service

    v = service.current_number(s)
    seen: set[str] = set()
    msgs = [ask_message(m, now, v, seen) for m in chat.messages(s, t)] if t is not None else []
    has_any = history.any_for(s, user_id)
    recent = None
    if q.get("recent") == "1" and has_any:
        rq = str(q.get("rq") or "").strip()[:80]
        rows = history.conversations(s, user_id, rq)
        recent = {
            "q": rq,
            "count": len(history.conversations(s, user_id)) if rq else len(rows),
            "groups": recent_groups(rows, today, here, t.id if t is not None else None),
            "url": f"{here}&recent=1",
            "back": f"{here}&c={t.id}" if t is not None else here,
        }
    sub = "New chat"
    if t is not None:
        sub = t.title or "Conversation"
        last_at = history.last_message_at(s, t) or t.created_at
        when = fmt.local(last_at) if last_at is not None else None
        if when is not None and when.date() < today:  # an older chat says when it was
            sub = f"{sub} · {fmt.day_month(when.date())}, {fmt.time_hm(when.time())}"
    start = None
    if t is None and recent is None:
        start = {
            "company": getattr(company, "name", "") or "",
            "worth": worth_asking(s, today),
        }
    working = next((m["id"] for m in msgs if m["kind"] == "pending"), "")
    return {
        "subject": "ask",
        "title": "Ask Othor AI",
        "is_proposal": False,
        "opening": "",
        "is_change": False,
        "placeholder": "",
        "suggest_goal": False,
        "messages": msgs,
        "counts": None,
        "has_set": False,
        "editing": True,
        "applied_once": False,
        "close": base,
        "here": f"{here}&c={t.id}" if t is not None else here,
        "back": here,  # where a question lands (the route adds its conversation)
        "edit_url": "",
        "focus": "",
        "focus_ready": False,
        "more_url": "",
        "empty": False,
        "prefill": "",
        "ask": True,
        "c": str(t.id) if t is not None else "",
        "start": start,
        # 0.43.3: the page the question is asked from, hidden; its scope (this page, another
        # page, or the whole of last night) is decided by code (othor.chat.scope), never ticked
        "page_path": str(request.url.path),
        "sub": sub,
        "has_recent": has_any,
        "recent": recent,
        "recent_url": f"{here}&recent=1" + (f"&c={t.id}" if t is not None else ""),
        "new_url": here,
        "working": working,
    }


def view(
    s: Session,
    request: Any,
    subject: str,
    *,
    editing: bool,
    today: dt.date,
    user_id: Any = None,
    now: dt.datetime | None = None,
    company: Any = None,
) -> dict[str, Any]:
    from othor.chat import changes, proposals

    if subject == "ask" and user_id is not None:  # 0.43: the person's own conversations
        return ask_panel(s, request, user_id=user_id, today=today, now=now, company=company)
    t = chat.thread(s, subject)
    is_change = changes.is_subject(t.subject)
    is_proposal = proposals.is_subject(t.subject)
    if is_proposal:
        proposals.open_set(s, t)
        s.commit()
    if t.subject == "questions":
        chat.open_set(s, t, today)
        s.commit()
    names = _source_names(s)
    msgs = []
    current = chat.last_set(s, t)
    focus = str(request.query_params.get("item") or "") if t.subject == "questions" else ""
    if focus and (current is None or focus not in {str(i["id"]) for i in prop_items(current)}):
        focus = ""
    for m in chat.messages(s, t):
        if focus and m is not current:
            continue  # the detail view: just this question
        p = m.proposal or {}
        msgs.append(
            {
                "role": m.role,
                "text": ""
                if focus
                else change_lead(m.text, prop_items(m))
                if is_change and m is current
                else m.text,
                "rows": _items(p.get("items") or [], names, t.subject, focus)
                if m is current
                else [],
                "applied": [
                    {**a, "effect": a.get("effect") or ""} for a in (p.get("applied") or [])
                ]
                if p.get("kind") == "applied"
                else [],
                "buttons": bool(p.get("buttons")) and m is current,
                # Ask (M26.6): the tool's card, computed by code, with where it came from
                "card": _card(_stored_card(p.get("card"))) if p.get("kind") == "answer" else None,
                # Chat 2.0 (0.43): a guided turn, drawn by components/chat_cards.html
                "turn": chat_cards_view.turn(p, m.id) if p.get("kind") == "turn" else None,
                "to_change": bool(p.get("change")),
                "intel": list(p.get("intel") or []),
                "current": m is current,
                "at": fmt.said_at(m.created_at) if m.created_at else "",
            }
        )
    here = request.url.path
    rest = [
        (k, v)
        for k, v in request.query_params.multi_items()
        if k not in ("panel", "subject", "edit", "item", "say")
    ]
    base = here + ("?" + urlencode(rest) if rest else "")
    sep = "&" if "?" in base else "?"
    open_url = f"{base}{sep}panel=othor&subject={t.subject}"
    plug = plugins.ask_about(s, t.subject) if plugins.is_ask_subject(t.subject) else None
    counts = pending.counts(current.proposal["items"]) if current is not None else None
    applied_once = any(m.get("applied") for m in msgs)
    return {
        "subject": t.subject,
        "title": (
            changes.title(s, t.subject)
            if is_change
            else "About this proposal"
            if is_proposal
            else (plug or {}).get("title") or TITLE.get(t.subject, "Othor AI")
        ),
        "is_proposal": is_proposal,
        "opening": (
            changes.opening(t.subject)
            if is_change and not msgs
            else "Ask me about your numbers, what Sweep found, which checks ran, your Business "
            "Model's changes or the questions waiting for you."
            if t.subject == "ask" and not msgs
            else (plug or {}).get("opening", "")
            if plug is not None and not msgs
            else ""
        ),
        "is_change": is_change,
        # 0.28: the goal chat's box shows a goal to copy before the first line
        "placeholder": (
            "e.g. Net revenue at least ₹60 Cr this financial year"
            if t.subject.startswith("ontology:goal")
            else ""
        ),
        # 0.28 (owner, 19 Nov 2026): Add a goal opens this chat; Suggest a goal above the box makes
        # a whole goal from the company's own numbers without a line from the owner
        "suggest_goal": t.subject == "ontology:goal" and not msgs,
        "messages": msgs,
        "counts": counts,
        "has_set": current is not None,
        # the reply box: when there's something to reshape, or a subject that takes free words
        # (Ask, Business Model changes); never on answered questions (#89: nothing to reply to)
        # 0.28 (owner, 19 Nov 2026): the goal chat as the chat screens: the box for the first
        # line, then Apply with Suggest edits beside it, the box only when Suggest edits is pressed
        "editing": (current is None or editing)
        if t.subject.startswith("ontology:goal")
        else (current is not None and (editing or any(m["role"] == "user" for m in msgs)))
        or is_proposal
        or is_change
        or t.subject == "ask"
        or plug is not None,
        "applied_once": applied_once,
        "close": base,
        "here": open_url,
        "edit_url": open_url + ("&item=" + focus if focus else "") + "&edit=1",
        "focus": focus,
        # the detail view's Apply only when that question has an answer to apply
        "focus_ready": bool(focus)
        and any(i["id"] == focus and pending.ready(i) for i in prop_items(current))
        if current is not None
        else False,
        # 0.43 (#204): when the suggestion is to skip, the detail view's button says Skip
        "focus_skip": bool(focus)
        and any(i["id"] == focus and i.get("choice") == "__later" for i in prop_items(current))
        if current is not None
        else False,
        "more_url": open_url + "&item=" if t.subject == "questions" else "",
        "empty": t.subject == "questions" and current is None and not msgs,
        # 2.4 L1: the level checklist's sentence, pre-filled in the box for the owner to edit
        "prefill": str(request.query_params.get("say") or "")[:300]
        if is_change or t.subject == "questions"
        else "",
    }
