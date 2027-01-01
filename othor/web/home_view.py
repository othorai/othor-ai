# SPDX-License-Identifier: Apache-2.0
"""Home (3a, 3aa, 3b, 10k; M10a): what the page shows, computed from the last run and the
Ontology. Nothing is copied from a board.

- Banners first: a source the last run couldn't read (10k), and recipients who unsubscribed or
  bounced in the last 7 days (10f "owner told").
- One card per active brief (today's issue) and the Sweep card, whose counts read the same
  overlay as Sweep and the brief ("counts agree").
- Proposals (open, not joins: those stay on the source's pane) and questions (one at a time).
- All caught up (3b): the Ontology versions written from Home lately.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor import figures
from othor.briefs import service as briefs
from othor.briefs.models import BriefIssue, Recipient
from othor.core import features, fmt
from othor.core.config import Settings
from othor.core.localtime import local_now
from othor.core.models import Company, Event
from othor.core.numbers import N
from othor.engine import sweep_text
from othor.engine.models import DETECTING_KINDS, Proposal, Run, SeriesMeta
from othor.home import answers
from othor.ontology import service
from othor.ontology import suggest as sweep_suggest
from othor.ontology.models import OntologyRecord, Question
from othor.ontology.questions import NEEDS_EXPLAIN, NEEDS_QUESTIONS
from othor.web import sweep_view as sv
from othor.web import weather_view

KIND_LABEL = {
    "suppression": "Suppression",
    "goal": "Goal",
    "definition_change": "Definition change",
    "breakdowns": "Breakdowns",
    "areas": "Areas",
    "duplicate_metric": "Same number twice",
    "percent_unit": "Unit",  # 0.53.1, #334
    "size_number": "New number",  # #76
    "direction": "Good direction",  # 0.40
    "member_change": "Suggested change",  # 0.49: from a member
}
CONFIDENCE = {"high": "High", "medium": "Medium", "low": "Low"}


def kind_label(kind: str, default: str | None = None) -> str:
    """A proposal's tag: the core's, or the plug-in kind's (Phase 0 §2)."""
    from othor.engine.proposals import PROPOSALS

    if kind in KIND_LABEL:
        return KIND_LABEL[kind]
    if kind in PROPOSALS:
        return PROPOSALS[kind].label
    return default if default is not None else kind


NOTICE_DAYS = 7


@dataclass
class Origin:
    label: str  # the question's tag: Morning Brief · Sweep · Metric gap
    upper: str  # the chat's kicker: MORNING BRIEF


def latest_run(s: Session) -> Run | None:
    return s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()


# --- banners --------------------------------------------------------------------------------


def billing_banners(company: Any, settings: Any) -> list[dict[str, Any]]:
    """0.60, Stripe: a payment that didn't go through, for admins (members get no banners)."""
    from othor.web.billing_view import failed_line

    text = failed_line(company, settings)
    if not text:
        return []
    return [
        {
            "lead": "Your last payment didn’t go through",
            "text": text,
            "action": "Update card",
            "href": "/billing#payment",
        }
    ]


def stale_banners(s: Session, run: Run | None, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """10k: each source the last run couldn't read, what it affects and since when."""
    from othor.connectors import naming
    from othor.connectors.models import Source

    if run is None or run.status != "partial":
        return []
    names = list((run.summary or {}).get("stale_sources") or [])
    if not names:
        return []
    metas = s.scalars(
        sa.select(SeriesMeta).where(SeriesMeta.stale.is_(True), SeriesMeta.last_run_id == run.id)
    ).all()
    issues = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == run.id)).all()
    sources = {x.name: x for x in s.scalars(sa.select(Source)).all()}
    metrics = spec.get("metrics", {})
    out = []
    for name in names:
        keys = sorted(
            {
                m.metric
                for m in metas
                if name in (metrics.get(m.metric, {}).get("sources") or [])
                or name in str(metrics.get(m.metric, {}).get("source_label", ""))
            },
            key=lambda k: spec.get("order", []).index(k) if k in spec.get("order", []) else 999,
        )
        last = [m.last_good_at for m in metas if m.metric in keys and m.last_good_at]
        since = min(last) if last else None
        # Home review #7 (owner, 7 Dec 2026): said once, in plain words: the numbers in running
        # text ("active customers, cash balance, cost of goods and 15 more numbers")
        shown = [fmt.lower_first(str(metrics.get(k, {}).get("name") or k)) for k in keys]
        in_briefs = [i for i in issues if set(i.body.get("stale") or []) & set(keys)]
        src = sources.get(name)
        parts = []
        if shown:
            nums = (
                _join(shown[:3]) + f" and {N.count(len(shown) - 3)} more numbers"
                if len(shown) > 3
                else _join(shown)
            )
            are = "is" if len(shown) == 1 else "are"
            when = f" from {fmt.date_short(since)}" if since else " from an earlier day"
            parts.append(f"{nums} {are}{when}")
            if in_briefs:
                n = len(in_briefs)
                parts[-1] += f", in {N.count(n)} brief{'s' if n != 1 else ''}"
        from othor.web.sources_view import KIND_NAME

        kind = KIND_NAME.get(src.kind, "") if src else ""
        # Home review #6 (owner, 7 Dec 2026): never the database's key ("erp_db"); the owner's own
        # name for it (#217), else its key in plain words with its kind: "ERP (MySQL)"
        if src is not None and src.display_name:
            lead = str(src.display_name)
        elif src is not None:
            words = naming.spoken(src).removeprefix("the ")
            lead = f"{words[:1].upper()}{words[1:]}" + (f" ({kind})" if kind else "")
        else:
            lead = "A source"
        if src is not None and src.status == "disconnected":
            lead += " disconnected"
            why = src.disconnect_reason or ""
            if src.disconnected_at:
                why += f" at {fmt.clock(src.disconnected_at)}" if why else ""
            if why:
                parts.insert(0, why[:1].upper() + why[1:])
        else:
            lead += " wasn’t read last night"
        out.append(
            {
                "lead": lead,
                "text": (". ".join(parts) + ".")
                if parts
                else "Its numbers keep their last values.",
                "href": f"/sources?s={src.id}&panel=reconnect" if src else "/sources",
                "action": "Reconnect →",
            }
        )
    return out


def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def recipient_notices(s: Session, now: dt.datetime) -> list[dict[str, Any]]:
    """Unsubscribes and bounces in the last week, until the owner dismisses them."""
    since = now - dt.timedelta(days=NOTICE_DAYS)
    evs = s.scalars(
        sa.select(Event)
        .where(
            Event.action.in_(("recipient.unsubscribed", "recipient.bounced")),
            Event.at >= since,
        )
        .order_by(Event.at.desc())
    ).all()
    dismissed = {
        e.object_id
        for e in s.scalars(sa.select(Event).where(Event.action == "home.notice_dismissed"))
    }
    out = []
    for e in evs:
        if str(e.id) in dismissed:
            continue
        r = s.scalars(sa.select(Recipient).where(Recipient.id == _uuid(e.object_id))).first()
        if r is None or r.status not in ("unsubscribed", "bounced"):
            continue  # undone or added back since
        b = briefs.get(s, r.brief_id)
        who = r.name or r.email
        what = "unsubscribed from" if e.action == "recipient.unsubscribed" else "bounced on"
        out.append(
            {
                "id": str(e.id),
                "text": f"{who} {what} {b.name if b else 'a brief'} · "
                f"{fmt.date_short(e.at.date())}",
                "href": f"/brief/{r.brief_id}/edit?tab=delivery",
            }
        )
    return out


def _uuid(v: Any) -> Any:
    import uuid

    try:
        return uuid.UUID(str(v))
    except ValueError:
        return None


# --- cards ----------------------------------------------------------------------------------


LATE_SEND_MINUTES = 30


class _Shown:
    """A stored issue with its body as shown today (`shown_issue.load`); everything else is the
    issue's own. Nothing is written."""

    def __init__(self, issue: Any, body: dict[str, Any]) -> None:
        self._issue, self.body = issue, body
        was = (issue.body or {}).get("title")
        self.title = body.get("title") if body.get("title") != was else issue.title

    def __getattr__(self, name: str) -> Any:
        return getattr(self._issue, name)


def _as_shown(s: Session, settings: Any, issue: Any) -> Any:
    from othor.briefs import shown_issue

    return _Shown(issue, shown_issue.load(s, settings, issue))


def _batched(
    s: Session, bs: list[Any], run: Run | None, company: Company, now: dt.datetime | None
) -> dict[str, Any]:
    """Every brief card's reads in one query each (Home review #10, owner 7 Dec 2026: the page
    read each brief's version, issue, recipients and emails one by one, about 13 queries a
    brief): the current versions, tonight's issues, the active recipients, each issue's sent
    emails and today's emails by status."""
    from othor.mail.models import Delivery

    ids = [b.id for b in bs] or [None]
    versions = briefs.current_many(s, bs)
    issues: dict[Any, BriefIssue] = {}
    if run is not None:
        for i in s.scalars(
            sa.select(BriefIssue)
            .where(BriefIssue.brief_id.in_(ids), BriefIssue.run_id == run.id)
            .order_by(BriefIssue.created_at)
        ):
            issues.setdefault(i.brief_id, i)
    recipients = dict(
        s.execute(
            sa.select(Recipient.brief_id, sa.func.count())
            .where(Recipient.brief_id.in_(ids), Recipient.status == "active")
            .group_by(Recipient.brief_id)
        ).all()
    )
    mail: dict[Any, dict[str, int]] = {}
    if now is not None:
        local = local_now(company, now)
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.UTC)
        for bid, status, n in s.execute(
            sa.select(BriefIssue.brief_id, Delivery.status, sa.func.count())
            .join(BriefIssue, BriefIssue.id == Delivery.brief_issue_id)
            .where(
                Delivery.kind == "brief",
                BriefIssue.brief_id.in_(ids),
                Delivery.created_at >= start,
            )
            .group_by(BriefIssue.brief_id, Delivery.status)
        ).all():
            mail.setdefault(bid, {})[str(status)] = int(n)
    return {"versions": versions, "issues": issues, "recipients": recipients, "mail": mail}


def _sent(s: Session, issue_ids: list[Any]) -> dict[Any, int]:
    from othor.mail.models import Delivery

    if not issue_ids:
        return {}
    return dict(
        s.execute(
            sa.select(Delivery.brief_issue_id, sa.func.count())
            .where(
                Delivery.kind == "brief",
                Delivery.brief_issue_id.in_(issue_ids),
                Delivery.status == "sent",
            )
            .group_by(Delivery.brief_issue_id)
        ).all()
    )


def _card_meta(head: str, rest: str) -> str:
    """ "4 findings · goes out at 6:00 AM IST …"; a quiet card's line starts with its time, its
    picture already says "Quiet day" (Home review #9)."""
    if head and rest:
        return f"{head} · {rest}"
    return head or rest[:1].upper() + rest[1:]


def issue_lead(body: dict[str, Any]) -> str | None:
    """The finding an issue's headline names (0.55.1): its stored lead (rules 13, 0.51), else, for
    an issue made before, the item the headline named then (`title.lead_headline`): the first that
    changed tonight (good news only when nothing else is in the brief), else the top one."""
    if body.get("lead"):
        return str(body["lead"])
    items = body.get("items") or []
    if not items:
        return None
    from othor.briefs.title import CHANGED

    pool = [i for i in items if i.get("reads") != "good_news"] or items
    top = next((i for i in pool if str(i.get("change") or "").startswith(CHANGED)), items[0])
    fp = top.get("fingerprint")
    return str(fp) if fp else None


def _first_day(company: Company, now: dt.datetime | None) -> bool:
    """A visitor's sample copy on the day it was made: its brief emails start the next morning
    (owner, 13 Dec 2026), so that day's card doesn't say one goes out."""
    from othor.core.models import utcnow

    today = local_now(company, now or utcnow()).date()
    return local_now(company, company.created_at).date() >= today


def brief_cards(
    s: Session,
    run: Run | None,
    company: Company,
    now: dt.datetime | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    from othor.briefs import shown_issue
    from othor.briefs.schedule import PERIODIC, kind
    from othor.briefs.words import card_title
    from othor.web.brief_view import band_dots, card_issue, card_svg, lead_chart_raw, next_line

    # #217: with sources the owner has named, each card's words as the brief shows them; 0.48:
    # always, so an issue made by older rules shows today's words (one figure, one place)
    named = settings is not None
    currency = shown_issue.company_currency(s, company.id)
    out = []
    leads: dict[str, str] = {}  # a lead item's fingerprint -> the first card it leads
    # 0.51 (#308): the default brief first, so its lead (the night's lead in its facts record)
    # is never another card's "Same lead as" and leads Home's hero
    bs = sorted(briefs.active(s), key=lambda x: not x.is_default)
    got = _batched(s, bs, run, company, now)
    picked: dict[Any, Any] = {}
    for b in bs:
        v = got["versions"].get(b.id)
        body = v.body if v else {}
        issue = got["issues"].get(b.id)
        # a rerun with no issue of its own, or a Weekly or Monthly brief between its issues:
        # its latest (`card_issue`, read only for those)
        if issue is None and run is not None and (run.kind == "rerun" or kind(body) in PERIODIC):
            issue = card_issue(s, b, body, run)
        picked[b.id] = (body, issue)
    sent_by = _sent(s, [i.id for _, i in picked.values() if i is not None])
    for b in bs:
        body, issue = picked[b.id]
        if issue is not None and named:
            issue = _as_shown(s, settings, issue)
        n = int(got["recipients"].get(b.id) or 0)
        sent = int(sent_by.get(issue.id) or 0) if issue is not None else 0
        time = body.get("time", "06:00")
        if issue is None:
            title, meta, rest = "", "No issue yet", ""
        else:
            items = len(issue.body.get("items") or [])
            # Home review #9 (owner, 7 Dec 2026): a quiet card's picture says "Quiet day"; its
            # line doesn't say it again
            head = "" if issue.quiet else f"{N.count(items)} finding{'s' if items != 1 else ''}"
            k = sent or n
            to = f"to {N.count(k)} recipient{'s' if k != 1 else ''}"
            rest = f"{'sent' if sent else 'goes out at'} {fmt.clock(time)} {to}"
            if company.origin == "sample" and not sent and _first_day(company, now):
                rest = ""  # a sample's first day: its brief emails start the next morning
            # a Weekly or Monthly brief's last (a same-day issue after a rerun keeps "sent")
            if run is not None and issue.run_id != run.id and issue.date != run.run_date:
                rest = next_line(body, run)
            if issue.status == "rerun" and run is not None:  # Run again now (v0.11)
                from othor.web.again_view import updated_line

                rest = (updated_line(s, issue, run) or rest) + (f" · sent {to}" if sent else "")
            meta = _card_meta(head, rest)
            title = card_title(issue.body, issue.title)
        # amber dot: a stale tile or a breached watch in this brief's scope
        flag = bool(issue and (issue.body.get("stale") or issue.body.get("watching")))
        body_shown = issue.body if issue else None
        # A lead shared with another card (owner, 21 Nov 2026): a brief whose lead already leads
        # an earlier card says so and shows its own next item; the brief itself keeps its order.
        # 0.55.1 (owner, 9 Dec 2026): "Shares its top finding with Leadership · next: …" and
        # "2 more findings" (was "Same lead as Leadership"), on the finding each headline names
        shares = ""
        items_ = (issue.body.get("items") or []) if issue else []
        lead_fp = issue_lead(issue.body) if items_ and not issue.quiet else None
        if lead_fp and lead_fp in leads and len(items_) > 1:
            others = [i for i in items_ if str(i.get("fingerprint")) != lead_fp]
            body_shown = {**issue.body, "items": others}
            nxt = str(others[0].get("title") or "") if others else ""
            if nxt:
                # 9 Dec 2026 (owner): the shared lead is a small line above; the headline is the
                # card's own next finding, whole
                shares = f"Shares its top finding with {leads[lead_fp]}"
                title = nxt
            more = len(others)
            meta = _card_meta(f"{N.count(more)} more finding{'s' if more != 1 else ''}", rest)
        elif lead_fp:
            leads.setdefault(lead_fp, b.name)
        # Home review #10: the card's chart drawn once and kept (`card_svg`), not on every visit
        raw = lead_chart_raw(body_shown, quiet=issue.quiet) if issue else None
        # for the morning checklist: due tonight (a Weekly or Monthly brief between its issues
        # isn't), made, sent, or not yet due
        here = issue is not None and run is not None and issue.run_id == run.id
        clock_now = local_now(company, now).time() if now is not None else None
        today = {"sent": 0, "failed": 0, "bounced": 0, **got["mail"].get(b.id, {})}
        due_at = dt.datetime.combine(dt.date(2000, 1, 1), dt.time.fromisoformat(time))
        out.append(
            {
                "due_today": issue is None or here or issue.status == "rerun",
                "made": issue is not None,
                "sent": sent,
                "recipients": n,
                "time": time,
                "bounced": today["bounced"],
                "due_passed": clock_now is None or clock_now >= dt.time.fromisoformat(time),
                # System Health's Email delivery (owner, 17 Nov 2026): today's emails of this
                # brief, from whichever run made them; "not sent yet" only 30 min after its time
                "sent_today": today["sent"],
                "failed": today["failed"],
                "late": clock_now is None
                or clock_now >= (due_at + dt.timedelta(minutes=LATE_SEND_MINUTES)).time(),
                "new": int((issue.body.get("since") or {}).get("new") or 0) if issue else 0,
                "id": b.id,
                "name": b.name,
                "title": title,
                "shares": shares,
                "meta": meta,
                "flag": flag,
                "chart_svg": card_svg(raw, currency),
                # Home's band draws the first card's finding in dots; a card that shows its own
                # next finding never leads the band
                "dots": band_dots(body_shown, None if shares else lead_fp),
                "chart": None,
                # the stack counts the items the card shows (a shared lead's card: without it)
                "count": len((body_shown or {}).get("items") or []),
                "quiet": bool(issue is None or issue.quiet),
                "default": bool(b.is_default),
            }
        )
    return out


BRIEF_CARDS_MAX = 6  # two rows of three (owner, 11 Nov 2026)


def brief_row(cards: list[dict[str, Any]]) -> dict[str, Any]:
    """Home's briefs (design B2): those with things that need you first (most first), quiet ones
    after, in their own order otherwise; at most two rows. With more than six, five cards and a
    sixth that groups the rest and opens the Morning Brief."""
    # 0.51 (#308): the default brief, whose lead is the night's, first while it has items: the
    # hero names the item its headline, Big Picture and the brief card name
    ordered = sorted(
        cards,
        key=lambda c: (
            c.get("quiet", False),
            not c.get("default", False),
            -int(c.get("count") or 0),
        ),
    )
    if len(ordered) <= BRIEF_CARDS_MAX:
        return {"cards": ordered, "rest": [], "more": None}
    shown, rest = ordered[: BRIEF_CARDS_MAX - 1], ordered[BRIEF_CARDS_MAX - 1 :]
    need = sum(1 for c in rest if int(c.get("count") or 0))
    return {
        "cards": shown,
        "rest": rest,
        "more": {"n": len(rest), "need": need, "href": "/brief"},
    }


def sweep_box_rows(
    new: list[dict[str, Any]],
    old: list[dict[str, Any]],
    *,
    found: int,
    n_new: int,
    in_briefs: set[str],
) -> dict[str, Any]:
    """Home's Sweep box (design B2): the three open findings with the most money, each marked when
    it's already in a brief, and how many more Sweep holds."""
    top = sorted(new + old, key=lambda c: (-c["raw"], c["fp"]))[:3]
    rows = [{**c, "in_brief": c["fp"] in in_briefs} for c in top]
    return {
        "rows": rows,
        "found": found,
        "new": n_new,
        "top": sum((c["raw"] for c in top), Decimal(0)),
        "more": max(found - len(rows), 0),
    }


# what a check that couldn't run is waiting for: an answer on Home, or more history (Sweep's
# coverage `needs`, sweep_text.NEEDS)
ANSWERABLE = {"entity", "reconcile", "pair", "threshold", "distribution"}


def _pending_needs(s: Session) -> set[str]:
    """The needs a question still asks about (open or set aside), for the checks strip."""
    from othor.ontology.models import Question

    rows = s.scalars(
        sa.select(Question.unblocks).where(
            Question.kind == "needs", Question.status.in_(("open", "skipped"))
        )
    )
    return {str((u or {}).get("needs") or "") for u in rows} - {""}


def checks_strip(
    rv: Any,
    questions: int,
    proposals: int = 0,
    later: int = 0,
    splits: str = "",
    pending: set[str] | None = None,
) -> dict[str, Any]:
    """Home's checks strip (owner's design, 11 Nov 2026): how many of the shipped checks ran in
    the last run, and why the rest didn't, read from the run's coverage. Its state picks the
    line and the one button: all ran and quiet (Open brief), all ran and found something (Open
    Sweep), some not run: the button always leads to what updates the Ontology (owner, 12 Nov
    2026): an open "Split your numbers by …" proposal first (one Accept lets most checks run,
    v0.11), then Answer questions, else Review proposals, else Update the Ontology; Open Sweep
    only once every check ran."""
    cov = {c["detector"]: c for c in rv.doc.get("coverage", [])}
    order = {"ran": 0, "waiting": 1, "history": 2, "cannot": 3}
    kinds = []
    names: dict[str, list[tuple[str, str]]] = {k: [] for k in order}  # the info box's lists
    # 0.48 (one figure, one place): the checks Sweep's strip counts (`figures.checks`), a
    # plug-in's check with them, and the outside-numbers check where it isn't on
    core = sv.shipped()
    for name in [n for n in core if n in cov] + sorted(n for n in cov if n not in core):
        c = cov[name]
        if c["status"] in ("ran", "partly"):
            kind = "ran"
        elif c.get("needs") in ANSWERABLE and (pending is None or c.get("needs") in pending):
            # 0.27.2: waiting on the owner only while its question is open or set aside; once
            # answered (a question is never asked twice) and still blocked, it can't run
            kind = "waiting"
        elif c.get("needs") == "forecast":
            kind = "history"
        else:
            kind = "cannot"
        kinds.append(kind)
        need = "" if kind == "ran" else sweep_text.NEEDS.get(c.get("needs") or "", "")
        names[kind].append((sweep_text.name_of(name), need))
    if sweep_text.OUTSIDE not in cov and figures.outside_on():  # the strip's grey square
        off = sv._outside_off()
        kinds.append("cannot")
        names["cannot"].append((str(off["label"]), str(off["missing"])))
    kinds.sort(key=order.__getitem__)
    n = {k: kinds.count(k) for k in order}
    counted = figures.checks(rv.doc.get("coverage", []))
    total = counted["total"]
    when = {"nightly": "last night", "dry": "in the first run", "rerun": "today"}.get(
        getattr(rv.run, "kind", ""), "in the last run"
    )
    found = int(rv.counts.get("findings", 0))
    pct = figures.share(counted["ran"], total) or 0
    # "Intelligence" (owner, 12 Nov 2026): the share of the shipped checks that ran; the info
    # box says so in its first line
    lead = f"At {pct}% Intelligence."
    q = f"{N.count(questions)} question{'s' if questions != 1 else ''}"
    # every check that is on ran (a plug-in's check not on stays counted, grey, as on Sweep)
    if total and counted["ran"] + counted["not_on"] == total:
        if found:
            state, tail = (
                "all_found",
                f"{N.count(found)} thing{'s' if found != 1 else ''} found.",
            )
            action = ("Open Sweep", "/sweep")
        else:
            state, tail, action = "all_quiet", "Nothing needs you today.", ("Open brief", "/brief")
    else:
        state = "partial"
        if splits:
            tail = f"{splits} so more checks can run."
            action = ("Review the split", "/ontology#proposals")
        elif questions and n["waiting"]:
            reach = round(100 * (n["ran"] + n["waiting"]) / total)
            answers = f"{N.count(questions)} quick answer{'s' if questions != 1 else ''}"
            tail = f"Reach {reach}% with {answers}."
            action = (f"Answer {q}", "/home?panel=othor&subject=questions")
        elif later and n["waiting"]:
            aside = f"{N.count(later)} question{'s' if later != 1 else ''}"
            tail = f"You set aside {aside}; answering turns on up to {N.count(n['waiting'])} more."
            action = ("Answer questions", "/home?panel=othor&subject=questions")
        elif proposals:
            p = f"{N.count(proposals)} proposal{'s' if proposals != 1 else ''}"
            tail = f"Review {p} that change what the checks can see."
            action = ("Review proposals", "/ontology#proposals")
        elif n["history"] and not n["waiting"]:
            h = n["history"]
            tail = f"{N.count(h)} more turn{'s' if h == 1 else ''} on as your history grows."
            action = ("Update the Business Model", "/ontology")
        else:
            tail, action = "See what each check needs.", ("Update the Business Model", "/ontology")
    meaning = {
        "ran": "Ran on the latest numbers. What they found is in Sweep.",
        "waiting": (
            (
                f"Turn on when you answer {q} about your data."
                if questions
                else "Turn on when you answer the questions about your data."
            )
            if n["waiting"]
            else "Nothing to answer."
        ),
        "history": (
            "Turn on by themselves as more history builds up."
            if n["history"]
            else "Nothing waiting on history."
        ),
        "cannot": (
            "Your sources don’t have what these need. If your data has it, tell Othor AI."
            if n["cannot"]
            else "Every check can run on your data."
        ),
    }
    labels = {
        "ran": "Ran",
        "waiting": "Waiting on you",
        "history": "Needs more history",
        "cannot": "Can’t run with your data",
    }
    groups = [
        {"key": k, "label": labels[k], "n": n[k], "text": meaning[k], "checks": names[k]}
        for k in order
    ]
    # the bar's parts, each with its width class (f1…f12: no inline style, all built by the CSS)
    bar = [{"key": k, "cls": f"{k} f{min(n[k], 12)}"} for k in order if n[k]]
    return {
        "state": state,
        "pct": pct,
        "lead": lead,
        "tail": tail,
        "action": action,
        "total": total,
        "segments": kinds,
        "explain": (
            f"{pct}% Intelligence means {N.count(n['ran'])} of the {N.count(total)} checks "
            f"Sweep runs every night could run on your data {when}."
        ),
        "groups": groups,
        "bar": bar,
        **n,
    }


def last_detecting(s: Session, settings: Settings, today: dt.date) -> Any:
    """The last run that ran the detectors, loaded once for the Sweep card and the checks strip."""
    runs = sv.detecting_runs(s)
    return sv.load(s, settings, runs[0], today) if runs else None


def sweep_card(s: Session, rv: Any) -> dict[str, Any] | None:
    if rv is None:
        return None
    c = rv.counts
    return {
        "tests": f"{N.count(figures.tests_run(rv.doc))} tests last night · "
        f"{N.count(len(sv.shipped()))} detectors",
        "meta": f"{N.count(c['findings'])} finding{'s' if c['findings'] != 1 else ''} · "
        f"{N.count(c['suppressed'])} suppressed",
        "fps": {f["fingerprint"] for f in rv.shown},
        # leads with the Sweep page's first card that has a chart (M11c)
        **_lead(rv, _in_briefs(s, rv)),
        "n": c["findings"],
        "count": f"{N.count(c['findings'])} finding{'s' if c['findings'] != 1 else ''}",
    }


def sweep_box(s: Session, rv: Any) -> dict[str, Any] | None:
    """Home's Sweep box (design B2), from the last run that ran the detectors."""
    if rv is None:
        return None
    raw = {f["fingerprint"]: Decimal(str(f.get("money") or 0)) for f in rv.shown}
    new, old = sv.finding_cards(rv)
    for c in new + old:
        c["raw"] = raw.get(c["fp"], Decimal(0))
    box = sweep_box_rows(
        new,
        old,
        found=int(rv.counts.get("findings", 0)),
        n_new=int(rv.counts.get("new", 0)),
        in_briefs=_in_briefs(s, rv),
    )
    return {**box, "run": rv.run.number}


def _in_briefs(s: Session, rv: Any) -> set[str]:
    """Findings already in today's briefs: the Sweep page lists them as one line, not as cards."""
    if not features.BRIEFS:
        return set()
    from othor.web import brief_view

    return set(brief_view.in_todays_briefs(s, rv.run)["fps"])


def _lead(rv: Any, in_briefs: set[str] | frozenset[str] = frozenset()) -> dict[str, Any]:
    """The Sweep page's first card that has a chart: new findings by money, then open ones, less
    those already in today's briefs (as the page shows them). If every charted finding is in a
    brief, the first charted one of all."""
    new, old = sv.finding_cards(rv)
    cards = new + old
    for pool in ([c for c in cards if c["fp"] not in in_briefs], cards):
        for c in pool:
            if c["chart"] is not None:
                return {"chart": c["chart"], "lead": c["title"]}
    return {"chart": None, "lead": ""}


# --- proposals and questions ---------------------------------------------------------------


def proposal_rows(s: Session) -> list[dict[str, Any]]:
    rows = s.scalars(
        sa.select(Proposal)
        .where(Proposal.status == "open", Proposal.kind != "join")
        .order_by(Proposal.created_at, Proposal.id)
    ).all()
    # twins (23 Nov 2026, indigodemo): two goals on the same number, year and target each made
    # an "at risk" proposal; the newest one stands for both, and a decision applies to both
    newest: dict[str, Proposal] = {}
    for p in rows:
        newest[twin_key(p)] = p
    return [proposal_row(p) for p in review_order(rows) if newest[twin_key(p)] is p]


def review_order(rows: Sequence[Proposal]) -> list[Proposal]:
    """#76: the numbers suggested for the company's size first, in their rank (the lead line
    sits above them), then every other proposal as it came (a stable sort). A member's suggested
    change (0.49) comes before them all (board e)."""

    def key(p: Proposal) -> tuple[int, int]:
        if p.kind == "member_change":  # 0.49: a person's own suggestion leads (board e)
            return (-1, 0)
        if p.kind == "size_number":
            return (0, int((p.evidence or {}).get("rank", 99)))
        return (1, 0)

    return sorted(rows, key=key)


def twin_key(p: Proposal) -> str:
    """Proposals that say the same thing (one definition, in figures)."""
    return figures.twin_key(p)


def open_twins(s: Session, p: Proposal) -> list[Proposal]:
    """The other open proposals that say the same as `p` (decided together with it)."""
    if p.kind != "goal":
        return []
    rows = s.scalars(
        sa.select(Proposal).where(
            Proposal.status == "open", Proposal.kind == "goal", Proposal.id != p.id
        )
    ).all()
    return [x for x in rows if twin_key(x) == twin_key(p)]


def decided_twins(s: Session, p: Proposal) -> list[Proposal]:
    """The twins decided together with `p` (same decision, same moment): undone with it."""
    if p.kind != "goal" or p.decided_at is None:
        return []
    rows = s.scalars(
        sa.select(Proposal).where(
            Proposal.kind == "goal",
            Proposal.id != p.id,
            Proposal.status == p.status,
            Proposal.decided_at == p.decided_at,
        )
    ).all()
    return [x for x in rows if twin_key(x) == twin_key(p)]


def proposal_row(p: Proposal) -> dict[str, Any]:
    from othor.engine.proposals import PROPOSALS

    ev = p.evidence or {}
    origin = p.origin or {}
    if p.kind == "goal":
        frm = "Morning Brief · forecast"
    elif p.kind == "suppression":
        frm = "Sweep · a finding that recurs"
    elif p.kind == "breakdowns":
        frm = "Sources · your tables"
    elif p.kind == "duplicate_metric":
        frm = "Sweep · your numbers"
    elif p.kind in ("areas", "percent_unit"):
        frm = "Business Model · your numbers"
    elif p.kind == "size_number":
        frm = "Othor AI · for your size"
    elif p.kind == "direction":  # 0.40: by its name (code) or Othor AI's reading of it
        frm = "From its name" if ev.get("by") == "name" else "Othor AI · from its name"
    elif p.kind == "member_change":  # 0.49: "from Rohit Mehra · Tell Othor AI"
        from othor.chat.from_member import from_line

        frm = from_line(p)
    elif p.kind in PROPOSALS:
        frm = PROPOSALS[p.kind].from_line(p)
    else:
        frm = "Home · your answers"
    del origin
    text, line = p.text, ev.get("line", "")
    if p.kind == "goal" and p.status == "open":
        text, line = goal_words_now(p, text, line)
    return {
        "id": str(p.id),
        "kind": kind_label(p.kind),
        "kind_key": p.kind,
        "text": text,
        "line": line,
        "from": frm,
        "confidence": CONFIDENCE.get(ev.get("confidence", ""), "Medium"),
        "status": p.status,
        **(size_row(p) if p.kind == "size_number" else {}),
    }


def goal_words_now(p: Proposal, text: str, line: str) -> tuple[str, str]:
    """An open goal proposal in tonight's figures (0.48, one figure, one place): it was written
    on the night it was made, so beside the goal rows (tonight's projection) it said another
    figure for the same goal. Its head stays; the one goal wording and how far short are written
    from the goal as every page shows it tonight (`figures.goals_shown`)."""
    from sqlalchemy.orm import object_session

    from othor.briefs import values
    from othor.engine.proposals import MARKS, mark_as

    s = object_session(p)
    key = str((p.evidence or {}).get("goal") or "")
    g = figures.goals_shown(s).get(key) if s is not None and key else None
    if not g or g.get("projection") is None or g.get("target") is None:
        return text, line
    if " · at today’s pace " in text:
        head = text.split(" · at today’s pace ", 1)[0]
    elif " target " in text and " → " in text:  # before 0.48: "… FY27 target ₹60 Cr → tracking …"
        head = text.split(" target ", 1)[0]
    else:
        return text, line
    unit = g.get("unit")
    text = f"{head} · {values.goal_words(unit, g['projection'], g['target'])}"
    short = figures.goal_short_by(g)
    if short > 0 and line.startswith(tuple(MARKS.values())):
        line = f"{mark_as(g)} · short by {values.rounded(unit, short, like=g['target'])}"
        if g.get("lower") is not None and g.get("upper") is not None:
            rng = values.band(unit, g["lower"], g["upper"], like=g["target"])
            line += f" · {values.likely_range(rng)}"
    return text, line


def size_row(p: Proposal) -> dict[str, Any]:
    from othor.ontology.size_numbers import row_extra

    return row_extra(p)


def origin_of(q: Question, in_briefs: set[str]) -> Origin:
    sub = q.subject or {}
    if q.kind == "unmapped_plant":
        return Origin("Metric gap", "METRIC GAP")
    if sub.get("finding") and sub["finding"] in in_briefs:
        return Origin("Morning Brief", "MORNING BRIEF")
    return Origin("Sweep", "SWEEP")


def todays_brief_fps(s: Session, run: Run | None) -> set[str]:
    if run is None:
        return set()
    fps: set[str] = set()
    for i in s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == run.id)):
        fps |= {it["fingerprint"] for it in i.body.get("items") or []}
    return fps


def question_rows(qs: list[Question], in_briefs: set[str]) -> list[dict[str, Any]]:
    return [{"id": str(q.id), "text": q.text, "origin": origin_of(q, in_briefs).label} for q in qs]


# --- the page --------------------------------------------------------------------------------


def _todo(s: Session, today: dt.date) -> Any:
    """What to do today (Morning Brief 2.5, #110): the actions across today's briefs."""
    from othor.web import todo_view

    return todo_view.page(s, today, back="home")


def _to_forecasts(outlook: dict[str, Any] | None) -> dict[str, Any] | None:
    """#109 (owner, 25 Nov 2026): the week cards keep their quick panel on Home (in place, rule
    9), and the panel opens that week on Forecasts; with the Forecasts page installed the heading
    also opens it (`forecasts`). Without it nothing changes."""
    if not outlook or not weather_view.forecasts_on():
        return outlook
    return {**outlook, "forecasts": weather_view.FORECASTS}


def page(
    s: Session, settings: Settings, company: Company, today: dt.date, now: dt.datetime
) -> dict[str, Any]:
    run = latest_run(s)
    spec: dict[str, Any] = {}
    if run is not None:
        from othor.ontology import specs

        row = specs.by_id(s, run.spec_id)
        spec = dict(row.compiled) if row else {}
    props = proposal_rows(s)
    qs = answers.queue(s, today)
    rv = last_detecting(s, settings, today)
    cards = brief_cards(s, run, company, now, settings)
    fps = todays_brief_fps(s, run)
    version = service.current_number(s)
    counts = []
    if review := figures.to_review(s):
        counts.append(f"{N.count(review)} to review")
    if qs:
        counts.append(f"{N.count(len(qs))} question{'s' if len(qs) != 1 else ''}")
    if not counts:
        counts.append("Nothing to review")
    counts.append(f"Business Model v{version}")
    updated = None
    if run is not None and run.ended_at is not None:
        end = local_now(company, run.ended_at)
        day = "today" if end.date() == today else fmt.date_short(end.date())
        updated = f"Updated {day} {fmt.clock(end.time(), on=end.date())}"
    order = answers.todays_order(s, today, _tz(company))
    sources = source_rows(s, settings, rv.run if rv is not None else None)
    checks = (
        checks_strip(
            rv,
            len(qs),
            len(props),
            len(answers.set_aside(s, today)),
            splits=next((p["text"] for p in props if p["kind"] == KIND_LABEL["breakdowns"]), ""),
            pending=_pending_needs(s),
        )
        if rv is not None
        else None
    )
    return {
        # the lights (owner, 16 Nov 2026), first under the title; the full list in a panel
        "lights": _lights(s, settings, company, run, rv, sources, checks, cards, spec, now),
        # the free trial (open sign-up, owner 16 Nov 2026): days left, amber for the last 3
        "trial": trial(company, now, settings),
        "questions_left": questions_summary(order, today),
        "decided_left": decided_summary(s),
        "run": run,
        "counts": " · ".join(counts),
        "updated": updated,
        "banners": [*billing_banners(company, settings), *stale_banners(s, run, spec)],
        "notices": recipient_notices(s, now),
        "cards": cards,
        "briefs": brief_row(cards),
        "swept": sweep_box(s, rv),
        # v0.12: the company's weather, from the run the checks strip reads
        "weather": weather_view.banner(settings, rv.run if rv is not None else None),
        "outlook": _to_forecasts(
            weather_view.outlook(settings, rv.run if rv is not None else None, today)
        ),
        # What to do (Morning Brief 2.5, #110): today's first steps across the briefs
        "todo": _todo(s, today),
        "weather_run": rv.run if rv is not None else None,
        "checks": checks,
        "proposals": props,
        "sources": sources,
        "questions": question_rows(qs[:3], fps),
        "question_count": len(qs),
        "version": version,
    }


def _lights(
    s: Session,
    settings: Settings,
    company: Company,
    run: Run | None,
    rv: Any,
    sources: list[dict[str, Any]],
    checks: dict[str, Any] | None,
    cards: list[dict[str, Any]],
    spec: dict[str, Any],
    now: dt.datetime,
) -> dict[str, Any] | None:
    """Home's lights for the latest run (`lights_view`)."""
    if run is None:
        return None
    from othor.engine.store import RunFiles, read_json
    from othor.web import lights_view

    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    outputs = read_json(files.outputs_json) or {}
    if checks and rv is not None:
        # 0.47.2 (ABG, 4 Dec: "10 of 11" beside Sweep's "10 / 12"): how many ran is Sweep's own
        # count of its squares, the outside-numbers check with them; a plug-in check that
        # didn't run says why
        st = sv.strip(rv, s)
        off = [
            f"{r['label']}: {r['missing'][:1].lower()}{r['missing'][1:]}"
            for r in st["segments"]
            if r.get("plugin") and r["kind"] == "off" and r.get("missing")
        ]
        checks = {
            **checks,
            "ran": st["active"],
            "total": st["total"],
            "plugins_off": off,
            # a plug-in's check that isn't on says why by name, not as one that can't run
            "cannot": max(0, int(checks.get("cannot") or 0) - len(off)),
        }
    facts = lights_view.gather(s, company, run, rv, sources, checks, cards, outputs, spec, now)
    return lights_view.lights(facts)


# --- Home's Data sources table (#57, owner 14 Nov 2026) ---------------------------------------


def source_status(name: str, facts: dict[str, Any] | None) -> tuple[str, str, str]:
    """(status, dot, newest data) for one source, from the run's stored weather facts: whether
    it was read, and whether it had rows for yesterday (`weather.freshness`)."""
    if facts is None:
        return ("Not read yet", "muted", "–")
    f = (facts.get("sources_fresh") or {}).get(name)
    newest = fmt.day_month(dt.date.fromisoformat(f["newest"])) if f and f.get("newest") else "–"
    if name in (facts.get("unread") or []):
        return ("Couldn’t be read", "neg", newest)
    if f is None:
        return ("Not used yet", "muted", "–")
    if f.get("newest") is None:
        return ("No daily numbers", "muted", "–")
    if f.get("updated"):
        return ("Updated", "ok", newest)
    # owner, 23 Nov 2026: no rows yesterday on a day this source is usually quiet (a sales
    # warehouse on Sundays, a sheet updated weekly) is not a gap: no warning, as Learn › Home says.
    # Runs stored before `late` was kept say nothing about the usual days, so they still warn.
    if f.get("late") is False:
        return ("Up to date", "ok", newest)
    # #82 (owner, 18 Nov 2026): newest data older than the last read on a day it usually has rows:
    # a warning dot and the date it stopped at
    return (f"Not updated since {newest}", "warn", newest)


NEWEST_WHY = {  # #82: why a source shows no newest date, said instead of a bare dash
    "Not used yet": "No number reads it yet",
    "No daily numbers": "Its numbers carry no daily dates",
    "Not read yet": "Read for the first time tonight",
}


def source_rows(s: Session, settings: Settings, run: Any) -> list[dict[str, Any]]:
    """One row per connected source: its name and kind, its update status from the run Home
    reads, and when it was last read."""
    from othor.web import sources_view as srcv

    got = weather_view._stored(settings, run)
    facts = got[1].get("facts") if got is not None else None
    from othor.web.ontology_view import in_briefs

    rows = []
    used: dict[str, list[str]] | None = None  # the briefs per metric, read once for all cards
    for src in srcv.sources(s):  # the same list as the Data sources page
        if src.status not in ("connected", "paused", "disconnected"):
            continue
        used = in_briefs(s) if used is None else used
        card = srcv.source_card(s, src, briefs_by=used)
        status, dot, newest = source_status(src.name, facts)
        rows.append(
            {
                "id": str(src.id),
                "name": src.name,
                "state": src.status,
                "kind": src.kind,
                "title": card.title,
                "status": status,
                "dot": dot,
                "newest": newest,
                "newest_why": NEWEST_WHY.get(status, "") if newest == "–" else "",
                "last_read": card.last_read,
            }
        )
    return rows


# --- the questions panel (3aa; v0.11, docs/plans/questions-panel.md part 1) -------------------

DONT_HAVE = "We don't have this"
CANT_DECIDE = "Othor AI can't decide this one yet."
SWEEP_COUNT = re.compile(r"\b(a|\d+) Sweep tests?\b")
# notes that ask the owner to type the answer (the box opens with them)
TYPE_NOTES = {
    "Type the dates it runs, below.",
    "Type the plant's name below.",
    "Type the plant's name only.",
    "Type your answer below.",
    sweep_suggest.NO_COLUMN,  # #145: a typed column for single order values
    sweep_suggest.WHICH_NUMBER,
}


def panel_page(src: str | None = None) -> str:
    """The page the questions panel sits on: Home, or Sweep at one run when `src` is
    "sweep-<run>" (M15.2: "Answer 1 question" opens in place on Sweep). Anything else is Home,
    so the value can never send the owner elsewhere."""
    if src and re.fullmatch(r"sweep-[0-9]{1,9}", src):
        return f"/sweep?run={src.split('-', 1)[1]}"
    return "/home"


def panel_url_id(qid: Any, src: str | None = None) -> str:
    """A question's own URL in the panel (Back and Next link to it)."""
    page = panel_page(src)
    return f"{page}{'&' if '?' in page else '?'}panel=othor&subject=questions"


def panel_url(q: Question, src: str | None = None) -> str:
    return panel_url_id(q.id, src)


def why_parts(why: str) -> dict[str, str] | None:
    """The why line, with its count of Sweep tests linked to Sweep's Coverage where it says one
    ("Without it, 2 Sweep tests could not run last night")."""
    if not why:
        return None
    m = SWEEP_COUNT.search(why)
    if m is None:
        return {"pre": why, "link": "", "href": "", "post": ""}
    return {
        "pre": why[: m.start()],
        "link": m.group(0),
        "href": "/sweep#detectors",
        "post": why[m.end() :],
    }


def questions_summary(order: list[Question], today: dt.date) -> str:
    """What's left after the panel ("3 answered · 1 for later"), for Home's Questions box."""
    done = sum(1 for q in order if q.status == "answered")
    later = sum(1 for q in order if answers.set_aside_today(q, today))
    parts = []
    if done:
        parts.append(f"{N.count(done)} answered")
    if later:
        parts.append(f"{N.count(later)} for later")
    return " · ".join(parts)


def decided_summary(s: Session) -> str:
    """Home's quiet count of decisions by Othor AI to check (v0.12): "2 decisions by Othor AI
    to check"; empty when there are none."""
    n = len(answers.decided_records(s))
    if not n:
        return ""
    return f"{N.count(n)} {'decision' if n == 1 else 'decisions'} by Othor AI to check"


def next_open_after(order: list[Question], q: Question, today: dt.date) -> Question | None:
    """Where Ask me later moves on to: the next question still waiting after this one, then
    from the start; None when none is left (the panel closes)."""
    ids = [x.id for x in order]
    at = ids.index(q.id) if q.id in ids else -1
    for x in order[at + 1 :] + order[: max(at, 0)]:
        if x.id != q.id and answers.is_open(x, today):
            return x
    return None


def _named_why(s: Session, company: Company, why: str) -> str:
    from othor.briefs.shown_issue import source_names
    from othor.connectors import naming

    return naming.shown(why, source_names(s, company.id)) if why else why


def questions_panel(
    s: Session,
    company: Company,
    today: dt.date,
    *,
    current: Question | None = None,
    follow_up: list[str] | None = None,
    note: str | None = None,
    prefill: str = "",
    src: str | None = None,
) -> dict[str, Any]:
    """One question per screen: the step line and the segments, the question with its source
    tag and why, its replies as radio cards, the answer box; a waiting draft with Apply and Edit;
    an answered question with what it did, Undo and Change answer; Back and Next (Done on the
    last). Every word and number comes from the question and its records."""
    run = latest_run(s)
    fps = todays_brief_fps(s, run)
    order = answers.todays_order(s, today, _tz(company))
    if not order:
        return {"empty": True}
    ids = [x.id for x in order]
    if current is not None and current.id in ids:
        at = ids.index(current.id)
    else:
        # #54: the first waiting question, else the first set aside (still answerable, as Home
        # says); never one already answered: with every question answered, nothing is left
        at = next((k for k, x in enumerate(order) if answers.is_open(x, today)), -1)
        if at < 0:
            at = next((k for k, x in enumerate(order) if x.status == "skipped"), -1)
        if at < 0:
            return {"empty": True}
    q = order[at]
    answered = sum(1 for x in order if x.status == "answered")
    segs = [
        " ".join(
            c for c in ("done" if x.status == "answered" else "", "now" if k == at else "") if c
        )
        for k, x in enumerate(order)
    ]
    need = str((q.subject or {}).get("needs") or "") if q.kind == "needs" else ""
    view: dict[str, Any] = {
        "id": str(q.id),
        "tag": origin_of(q, fps).upper,
        # v0.12: the owner's terms and what the check does, also on a question raised before
        # (no count of Sweep tests, #33)
        "text": NEEDS_QUESTIONS.get(need, q.text),
        # #217: a finding's sources by their own names; the stored question keeps the keys
        "why": why_parts(_named_why(s, company, NEEDS_EXPLAIN.get(need, q.why))),
        "note": None if note == CANT_DECIDE else note,
    }
    if q.status == "answered":
        rec = (
            s.scalars(
                sa.select(OntologyRecord).where(OntologyRecord.id == q.answer_record_id)
            ).first()
            if q.answer_record_id
            else None
        )
        ref = (rec.source_ref if rec is not None else None) or {}
        by_ai = ref.get("decided_by") == answers.DECIDED_BY
        view |= {
            "state": "answered",
            "answer": q.answer_text or "",
            "line": answers.record_line(rec),
            "did": answers.confirmation(q, rec),
            "version": q.answer_version,
            # Let Othor AI decide: tagged, its computed evidence, capped until confirmed
            "decided": {
                "evidence": str(ref.get("evidence") or ""),
                "cap": "Confidence capped at Medium until you confirm it on the Business Model.",
            }
            if by_ai
            else None,
        }
    elif q.draft:
        view |= {
            "state": "draft",
            "said": str(q.draft.get("text") or ""),
            "picked": bool(q.draft.get("picked")),
            "section": answers.draft_section(q),
            "lines": answers.draft_lines(s, q),
            "effect": answers.draft_effect(q),
        }
    else:
        replies = list(follow_up or [r for r in (q.quick_replies or []) if r != DONT_HAVE])
        free = q.kind != "needs_confirmation" and not follow_up
        cards = [
            {"value": answers.PICK + str(c["key"]), "label": c["label"], "sub": c["sub"]}
            for c in answers.suggestions(q)
        ]
        d = answers.decision(q)
        found = {"why": d.get("why") or "", "next": d.get("next") or "", "href": d.get("href")}
        view |= {
            "state": "ask",
            "replies": replies,
            "cards": cards,
            # Let Othor AI decide (v0.12): on the questions it can answer from the data
            "decide": q.kind == "needs" and not follow_up,
            # nothing found: say so and give the next step, no empty cards
            "nothing": found if q.kind == "needs" and not cards and found["why"] else None,
            # it couldn't decide: why, in one line, and the next step
            "cant": found if note == CANT_DECIDE and found["why"] else None,
            "free": free,
            # the box shows when there are no replies, when Othor AI asked for it typed, or
            # when Edit brought a draft's text back
            "typing": free and ((not replies and not cards) or bool(prefill) or note in TYPE_NOTES),
            "prefill": prefill,
            "dont_have": not follow_up and DONT_HAVE in (q.quick_replies or []),
            "later": q.skipped_until
            if q.status == "skipped" and q.skipped_until and q.skipped_until > today
            else None,
        }
    return {
        "empty": False,
        "at": at + 1,
        "total": len(order),
        "answered": answered,
        "segs": segs,
        "q": view,
        "back": panel_url(order[at - 1], src) if at > 0 else None,
        "next": panel_url(order[at + 1], src) if at < len(order) - 1 else None,
    }


def _tz(company: Company) -> Any:
    from zoneinfo import ZoneInfo

    return ZoneInfo(company.timezone)


def trial(company: Any, now: Any, settings: Any) -> dict[str, Any] | None:
    """A company on open sign-up's free trial: days left (counting today), and where to write."""
    ends = getattr(company, "trial_ends_at", None)
    if ends is None:
        return None
    left = max(0, -(-int((ends - now).total_seconds()) // 86400))
    from othor import plans
    from othor.core import contact

    # plans (16 Dec 2026): "Scale 100 · Free trial · 9 days left · See all plans", to the plans
    name = plans.of(company, settings).name if plans.billing_on(settings) else None
    return {
        "left": left,
        "urgent": left <= 3,
        "support": settings.support_email,
        "form": contact.available(settings),  # Contact us in the side panel (17 Nov 2026)
        "plan": name,
    }


def intelligence_share(
    s: Session, settings: Settings, today: dt.date, unlock: set[str] | None = None
) -> int | None:
    """The top bar's Intelligence share, as `checks_strip` counts it; with `unlock`, the same
    with those waiting checks counted as able to run (0.26.2: what applying answers buys; the
    night confirms it). None before the first run."""
    runs = sv.detecting_runs(s)
    rv = sv.load(s, settings, runs[0], today) if runs else None
    if rv is None:
        return None
    counted = figures.checks(
        rv.doc.get("coverage", []),
        also=lambda c: bool(unlock) and c["detector"] in unlock and c.get("needs") in ANSWERABLE,
    )
    return figures.share(counted["ran"], counted["total"])


def member_page(
    s: Session, settings: Settings, company: Company, today: dt.date, viewer: Any
) -> dict[str, Any]:
    """Home for a member (Members 2.0, 0.49): their briefs, their Sweep and their action plan,
    under the cyan band that names whose view it is. The company's weather line, the outlook of
    whole-company figures (unless they see company totals), System Health, Intelligence, Big
    Picture, the trial and the setup banners are the admins'. Every list here is already their
    part: the briefs (`othor.briefs.service.in_view`), the run view and the holds read the
    request's member view (`othor.core.viewing`)."""
    run = latest_run(s)
    rv = last_detecting(s, settings, today)
    cards = brief_cards(s, run, company, None, settings)
    updated = None
    if run is not None and run.ended_at is not None:
        end = local_now(company, run.ended_at)
        day = "today" if end.date() == today else fmt.date_short(end.date())
        updated = f"Updated {day} {fmt.clock(end.time(), on=end.date())}"
    totals = bool((viewer.scope or {}).get("company_totals"))
    weather = weather_view.banner(settings, rv.run if rv is not None else None)
    outlook = (
        _to_forecasts(weather_view.outlook(settings, rv.run if rv is not None else None, today))
        if totals
        else None
    )
    return {
        "member": {"who": f"{viewer.name} · {viewer.covers}", "covers": viewer.covers},
        "run": run,
        "updated": updated,
        "banners": [],
        "notices": [],
        "cards": cards,
        "briefs": brief_row(cards),
        "swept": sweep_box(s, rv),
        "weather": weather,
        "outlook": outlook,
        "todo": _todo(s, today),
        "weather_run": rv.run if rv is not None else None,
        "checks": None,
        "lights": None,
        "trial": None,
        "proposals": [],
        "questions": [],
        "question_count": 0,
        "size_lead": {"item": None},
    }
