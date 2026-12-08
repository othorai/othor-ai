# SPDX-License-Identifier: Apache-2.0
"""Short plain replies, by code (0.43.2, from the 1 Dec live check): a question that one or two
sentences and a link answer better than a card.

- Contact details (phone numbers, emails, addresses): Othor AI never sees them, so it says so
  plainly, says where they are kept, and links the Sweep finding that lists the customers the
  conversation is about (names only). No rule is stated as copy.
- How-to questions the app answers with a place: "How do I add someone to a brief?" → open
  Morning Brief, choose the brief, add them under Recipients, with a Go there link.

Never a model's words, never a figure that isn't in a stored result (a finding's title is the
night's own). Works the same with no model (rule 4)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa

CONTACT = re.compile(
    r"\b(phone|mobile|telephone|whats\s?app|e-?mail (?:address(?:es)?|ids?)|e-?mails? of|contact "
    r"(?:numbers?|details|info)|addresses|(?:their|home|postal|delivery|billing) address)\b",
    re.I,
)
WHAT = (
    (re.compile(r"phone|mobile|telephone|whats\s?app|contact numbers?", re.I), "phone numbers"),
    (re.compile(r"e-?mail", re.I), "email addresses"),
    (re.compile(r"address", re.I), "addresses"),
)
BRIEF_ADD = re.compile(
    r"\b(add|include|send)\b.{0,40}\b(someone|somebody|person|people|recipients?|colleague|"
    r"members?|him|her|them|my\s+\w+)\b.{0,30}\bbriefs?\b|\brecipients?\b.{0,30}\bbriefs?\b",
    re.I,
)
SOURCE_ADD = re.compile(r"\b(add|connect)\b.{0,30}\b(source|database|sheet)\b", re.I)


@dataclass
class Reply:
    text: str
    links: list[dict[str, str]] = field(default_factory=list)
    # 0.50: a request a page answers better than the panel ("make me a dashboard for cash"),
    # handed off as a draft card with its page's one action (a plug-in's `register_handoff`)
    handoff: dict[str, Any] | None = None


# 0.50: plug-ins' hand-offs, asked first: fn(ctx, text) -> Reply or None. The side panel never
# builds the thing itself; it drafts and hands it to its page, where the owner applies it.
HANDOFFS: list[Callable[[Any, str], Reply | None]] = []


def register_handoff(fn: Callable[[Any, str], Reply | None]) -> None:
    if fn not in HANDOFFS:
        HANDOFFS.append(fn)


def _what(text: str) -> str:
    for rx, said in WHAT:
        if rx.search(text):
            return said
    return "contact details"


def finding_for(ctx: Any, text: str) -> dict[str, str] | None:
    """The open finding of the last run the words are about, by the words and figures they
    share with its stored title ("the 15 quiet customers" → "15 customers still marked active
    haven't invoiced in 90+ days"); None when none shares any."""
    from othor.chat.suggest import latest_run
    from othor.engine.models import Finding

    s = getattr(ctx, "s", None)
    if s is None:
        return None
    run = latest_run(s)
    if run is None:
        return None
    words = {w for w in re.findall(r"[a-z]{4,}|\d+", text.lower())} - {"customers", "give", "them"}
    best: tuple[int, str, dict[str, str]] | None = None
    from othor.briefs.scope import viewer_keeps
    from othor.ontology.models import Spec

    spec = s.scalars(sa.select(Spec.compiled).where(Spec.id == run.spec_id)).first()
    for f in s.scalars(
        sa.select(Finding).where(Finding.run_id == run.id, Finding.status == "open")
    ):
        if not viewer_keeps(spec, "finding", dict(f.body or {})):
            continue  # a member's own findings only (0.49)
        title = str(((f.body or {}).get("text") or {}).get("title") or "").strip().rstrip(".")
        if not title:
            continue
        have = set(re.findall(r"[a-z]{4,}|\d+", title.lower()))
        score = len(words & have)
        if score and (best is None or (-score, f.fingerprint) < (-best[0], best[1])):
            best = (
                score,
                f.fingerprint,
                {"title": title, "url": f"/sweep/finding/{f.fingerprint}?run={run.number}"},
            )
    return best[2] if best else None


def brief_path(ctx: Any) -> str:
    """Where a brief's recipients are added: its Share panel (the first brief), else the list."""
    from othor.briefs.models import Brief

    s = getattr(ctx, "s", None)
    if s is None:
        return "/brief"
    b = s.scalars(
        sa.select(Brief)
        .where(Brief.deleted_at.is_(None), Brief.status == "active")
        .order_by(Brief.is_default.desc(), Brief.position, Brief.name)
        .limit(1)
    ).first()
    return f"/brief?panel=share&b={b.id}" if b is not None else "/brief"


def contact(ctx: Any, text: str, earlier: str = "") -> Reply:
    what = _what(text)
    said = f"I can't see {what} here. You'll find them in your customer list or sales system."
    f = finding_for(ctx, text) or (finding_for(ctx, earlier) if earlier else None)
    if f is None:
        return Reply(said, [{"text": "Open Sweep", "url": "/sweep"}])
    n = next((x for x in re.findall(r"\d+", text) if re.search(rf"\b{x}\b", f["title"])), "")
    if n:
        return Reply(
            f"{said} The {n} are listed in Sweep, by name.",
            [{"text": f"See the {n} in Sweep", "url": f["url"]}],
        )
    return Reply(
        f"{said} The customers in “{f['title']}” are listed in Sweep, by name.",
        [{"text": "See them in Sweep", "url": f["url"]}],
    )


def reply(ctx: Any, text: str, earlier: str = "") -> Reply | None:
    """The short reply for `text`, or None when it is a question for the answer loop."""
    for fn in HANDOFFS:
        got = fn(ctx, text)
        if got is not None:
            return got
    if CONTACT.search(text):
        return contact(ctx, text, earlier)
    if BRIEF_ADD.search(text):
        return Reply(
            "In the brief itself: open **Morning Brief**, choose the brief, and add them under "
            "**Recipients**.",
            [{"text": "Go to Morning Brief › Recipients", "url": brief_path(ctx)}],
        )
    if SOURCE_ADD.search(text) and re.search(r"\bhow\b", text, re.I):
        return Reply(
            "Open **Data sources** and add it there; its tables are read from the next night.",
            [{"text": "Go to Data sources", "url": "/sources"}],
        )
    return None
