# SPDX-License-Identifier: Apache-2.0
"""Update from a document: the 680 px panel's states (0.42, previews 03–06). Every count and line
is computed from the stored change list; nothing is copied from a preview."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy.orm import Session

from othor.bm_document import flow
from othor.bm_document.read import GROUPS
from othor.core import fmt
from othor.core.numbers import N
from othor.ontology.models import BmImport

TITLE = "Update from a document"
SUB = "Upload the Business Model document you edited, or one of your own"
KINDS = "Word, PDF, Markdown or text · up to 5 MB"
ERRORS = {
    "kind": "“{name}” isn’t a file Othor AI reads. Upload a Word, PDF, Markdown or text file.",
    "mismatch": "“{name}” isn’t the kind its name says. Save it again as Word, PDF, Markdown or "
    "text and upload it.",
    "too_big": "“{name}” is over 5 MB. Upload the Word or text version instead.",
    "empty": "“{name}” is empty.",
    "scan": "This PDF is a scan, so there’s no text to read. Upload the Word or text version "
    "instead.",
    "unreadable": "Othor AI couldn’t read “{name}”. Upload the Word or text version instead.",
    "too_many": "This document would change {n} entries, more than one list can hold (200). "
    "Upload it in parts, one section at a time.",
    "limited": "That’s 10 documents this hour. Upload it again in a little while.",
    "redrafted": "",
}
GOOD = {"change", "add", "remove", "answer", "accept", "decline", "rename"}


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{N.count(n)} {one if n == 1 else (many or one + 's')}"


def upload_state(
    s: Session,
    today: dt.date,
    now: dt.datetime,
    *,
    error: str | None = None,
    name: str = "",
    n: int = 0,
) -> dict[str, Any]:
    from othor.bm_document.build import counts

    c = counts(s, today)
    waiting = flow.waiting(s, now)
    start = (
        f"v{c['version']} · {_plural(c['entries'], 'entry', 'entries')}, with Othor AI’s "
        f"{_plural(c['suggestions'], 'suggestion')} and {_plural(c['questions'], 'open question')}"
    )
    out: dict[str, Any] = {
        "state": "upload",
        "title": TITLE,
        "sub": SUB,
        "kinds": KINDS,
        "accept": flow.ACCEPT,
        "start": start,
        "error": ERRORS[error].format(name=name, n=N.show(N.count(n))) if error in ERRORS else None,
        "waiting": None,
    }
    if waiting is not None:
        good = [r for r in waiting.rows.get("rows") or [] if r["kind"] != "chat"]
        out["waiting"] = {
            "id": str(waiting.id),
            "text": f"Your list from “{waiting.file_name}” "
            f"({fmt.day_month(waiting.created_at.date())}) is waiting: "
            f"{_plural(len(good), 'change')}.",
        }
    return out


def list_state(imp: BmImport) -> dict[str, Any]:
    rows = list(imp.rows.get("rows") or [])
    notes = dict(imp.rows.get("notes") or {})
    made = notes.get("made")
    sub = imp.file_name + (
        f" · made from v{notes['version']} on {fmt.day_month(dt.date.fromisoformat(made))}"
        if made and not notes.get("own")
        else " · not made by Othor AI"
        if notes.get("own")
        else ""
    )
    if imp.status == "undone":
        v = (imp.applied or {}).get("undone_version")
        return {
            "state": "undone",
            "title": TITLE,
            "sub": imp.file_name,
            "id": str(imp.id),
            "lead": f"Business Model v{v} puts back everything as it was before your document."
            if v
            else "Everything is as it was before your document.",
            "hint": "Your document’s list is kept for 7 days: open it again from ⋯ › Update "
            "from a document.",
        }
    if imp.status == "applied":
        return {
            "state": "applied",
            "title": TITLE,
            "sub": imp.file_name,
            "id": str(imp.id),
            "lead": f"Applied as Business Model v{imp.version_applied}: "
            f"{_plural(flow.applied_count(imp), 'change')}. It applies from tonight’s run.",
            "version": imp.version_applied,
        }
    if not rows:
        return {
            "state": "none",
            "title": TITLE,
            "sub": imp.file_name,
            "id": str(imp.id),
            "lead": "Your document matches the Business Model.",
            "hint": (
                f"Made from v{notes.get('version')} · "
                f"{_plural(int(notes.get('matched') or 0), 'entry', 'entries')}, all the "
                "same as now. Nothing to apply."
            )
            if not notes.get("own")
            else "Nothing in it changes the Business Model.",
        }
    good = [r for r in rows if r["kind"] in GOOD]
    checks = [r for r in rows if r["kind"] == "check"]
    chats = [r for r in rows if r["kind"] == "chat"]
    ticked = [r for r in rows if r["ticked"]]
    parts = [f"<b>{_plural(len(good), 'change')}</b> to apply"]
    if checks:
        parts.append(f"{N.count(len(checks))} to check")
    if chats:
        parts.append(f"{N.count(len(chats))} for the chat")
    groups = []
    for _ps, title in GROUPS:
        g = [r for r in rows if r["group"] == title]
        if g:
            groups.append((title, g))
    callouts = []
    if notes.get("redrafted"):
        callouts.append(
            (
                "",
                "The Business Model changed after this list was made, so it’s "
                "updated below. Check it and apply again.",
            )
        )
    if notes.get("model") is False and chats:
        refs = list(dict.fromkeys(r["ref"] or r["title"] for r in chats))[:3]
        n = len(good) + len(checks)
        callouts.append(
            (
                "warn",
                f"Othor AI can’t read text right now, so the "
                f"{_plural(n, 'change')} it could match line by "
                f"line {'is' if n == 1 else 'are'} below. Your own words in "
                f"{' and '.join(refs)} wait: try again later, or say them in the chat.",
            )
        )
    worked = notes.get("worked") or []
    return {
        "state": "list",
        "title": TITLE,
        "sub": sub,
        "id": str(imp.id),
        "lead": " · ".join(parts),
        "own": bool(notes.get("own")),
        "own_line": f"Othor AI read it and found {_plural(len(good) + len(checks), 'change')}."
        if notes.get("own")
        else "",
        "own_hint": "Your document has no entry numbers, so each change is matched by name; "
        "check the names before you apply."
        if notes.get("own")
        else "",
        "callouts": callouts,
        "groups": groups,
        "worked": (
            f"You also changed {_plural(len(worked), '“worked out” line')} "
            f"({' and '.join(worked) if len(worked) < 4 else ', '.join(worked)}). They come "
            "from your data every night, so they were left out."
        )
        if worked
        else "",
        "ticked": len(ticked),
        "foot": foot_line(len([r for r in rows if r["kind"] != "chat"]) - len(ticked), len(chats)),
        "total": len([r for r in rows if r["kind"] != "chat"]),
        "chats": len(chats),
    }


def foot_line(unticked: int, chats: int) -> str:
    parts = []
    if unticked:
        parts.append(f"{N.count(unticked)} unticked")
    if chats:
        parts.append(f"{N.count(chats)} for the chat")
    return " · ".join(parts)


def apply_label(n: int) -> str:
    return f"Apply {_plural(n, 'change')}"
