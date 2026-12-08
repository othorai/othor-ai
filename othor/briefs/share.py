# SPDX-License-Identifier: Apache-2.0
"""Share (0.42, docs/plans/brief-share.md): who gets a brief and when, from the brief's ⋯ menu.

Pure helpers, worked out by code: Othor AI's one suggested recipient (the person today's
question is for, else the owner of most of this week's items, else a member with no brief), the
schedule line ("Emailed every day at 6:00 AM IST") and when someone just added first gets it.
No model is called and no rows are read: names, the brief's computed items and the members.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from othor.briefs import schedule
from othor.core import fmt
from othor.core.numbers import N

# one-off sends ("Send today's only") per brief per local day (docs/security.md), counted from
# the day's `brief.sent_once` events, so the limit is exact for the company's own day
ONCE_PER_DAY = 10


@dataclass(frozen=True)
class Person:
    name: str
    email: str = ""
    role: str = ""
    status: str = "active"


@dataclass(frozen=True)
class Suggestion:
    name: str
    email: str  # "" for a Business Model owner with no known email
    role: str
    reason: str
    kind: str  # ask_today · owner · member


def _key(x: str) -> str:
    return " ".join(x.split()).casefold()


def suggest(
    *,
    ask_to: str | None,
    owners: list[dict[str, Any]],
    week_items: Iterable[dict[str, Any]],
    members: list[Person],
    on_brief: list[Person],
    with_a_brief: set[str],
) -> Suggestion | None:
    """The one person most worth adding, or None. `on_brief` is every row of this brief (any
    status: a person who unsubscribed or was taken off is never suggested again); `with_a_brief`
    the emails that get any brief now."""
    names = {_key(p.name) for p in on_brief if p.name.strip()}
    emails = {_key(p.email) for p in on_brief if p.email.strip()}
    by_name = {_key(m.name): m for m in members if m.name.strip()}

    def free(name: str, email: str) -> bool:
        return _key(name) not in names and (not email or _key(email) not in emails)

    def as_owner(o: dict[str, Any], reason: str, kind: str) -> Suggestion | None:
        name = str(o.get("name") or "").strip()
        member = by_name.get(_key(name))
        email = member.email if member else ""
        if not name or not free(name, email):
            return None
        return Suggestion(name, email, str(o.get("role") or ""), reason, kind)

    owner_of = {_key(str(o.get("name") or "")): o for o in owners if o.get("name")}
    if ask_to and _key(ask_to) in owner_of:
        got = as_owner(
            owner_of[_key(ask_to)], f"Today’s question is for {ask_to.split()[0]}", "ask_today"
        )
        if got is not None:
            return got
    # the owner of most of this week's items (each item once)
    held: dict[str, set[str]] = {}
    for item in week_items:
        fp = str(item.get("fingerprint") or "")
        for who in (item.get("text") or {}).get("owners") or []:
            k = _key(str(who.get("name") or ""))
            if k in owner_of and fp:
                held.setdefault(k, set()).add(fp)
    for k in sorted(held, key=lambda k: (-len(held[k]), k)):
        n = len(held[k])
        got = as_owner(owner_of[k], f"Owns {N.count(n)} of this week’s items", "owner")
        if got is not None:
            return got
    for m in sorted(members, key=lambda m: _key(m.name or m.email)):
        if (
            m.email
            and _key(m.email) not in {_key(e) for e in with_a_brief}
            and free(m.name, m.email)
        ):
            return Suggestion(m.name or m.email, m.email, m.role, "Gets no brief yet", "member")
    return None


def sent_line(body: dict[str, Any]) -> str:
    """ "Emailed every day at 6:00 AM IST", "… on weekdays …", "… every Monday …",
    "… on the 1st of each month …"."""
    k = schedule.kind(body)
    on = schedule.clean_on(k, body.get("on"))
    if k == "weekly":
        when = f"every {schedule.DAY_NAMES[schedule.WEEKDAYS.index(str(on))]}"
    elif k == "monthly":
        when = f"on the {schedule._nth(int(str(on)))} of each month"
    else:
        when = "on weekdays" if k == "weekdays" else "every day"
    return f"Emailed {when} at {fmt.clock(str(body.get('time') or '06:00'))}"


def first_send(body: dict[str, Any], now_local: dt.datetime) -> str:
    """When a change made now first shows in an email: "today", "tomorrow" or "Mon 2 Nov" (the
    brief's next send at its time)."""
    at = dt.time.fromisoformat(str(body.get("time") or "06:00"))
    today = now_local.date()
    day = today
    if not (schedule.sends_on(body, day) and now_local.time().replace(tzinfo=None) < at):
        day += dt.timedelta(days=1)
        for _ in range(40):
            if schedule.sends_on(body, day):
                break
            day += dt.timedelta(days=1)
    if day == today:
        return "today"
    return "tomorrow" if day == today + dt.timedelta(days=1) else fmt.date_short(day)


DELIVERY_FIELDS = ("schedule", "on", "time", "email_format")
FIELD_WORDS = {"schedule": "How often", "on": "On", "time": "Time", "email_format": "Email shows"}


def changed_field(before: dict[str, Any], after: dict[str, Any]) -> str | None:
    """The first Delivery field a change touched (for its toast), or None."""
    return next((f for f in DELIVERY_FIELDS if before.get(f) != after.get(f)), None)


def change_line(field: str, body: dict[str, Any]) -> str:
    """ "Time changed to 7:00 AM IST", "How often changed to Weekdays", "Email shows Full
    detail" (the toast; " · from tomorrow" is added by the page)."""
    if field == "time":
        return f"Time changed to {fmt.clock(str(body.get('time') or '06:00'))}"
    if field in ("schedule", "on"):
        return f"How often changed to {schedule.label(body)}"
    shows = "Full detail" if body.get("email_format") == "full" else "Simple · charts"
    return f"Email shows {shows}"
