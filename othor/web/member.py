# SPDX-License-Identifier: Apache-2.0
"""What a member may open (Members 2.0, 0.49): the allow-list every signed-in request passes
through (`othor.web.routes.pages.signed_in`), and the calm one-line state for everything else.

A member sees Home, Action plan, Morning Brief, Sweep, Forecasts, Dashboards (their own and those
shared with them, 0.50), Ask Othor AI and (when they may suggest changes) the Business Model, each
filtered to their scope; everything else (Data Spy, Look back, Weekly Digest, External signals,
People, Data sources, AI usage, Audit log, Settings, Big Picture, System Health) answers the calm
state, never an error page. Their actions are their own snoozes and mutes, their chat, and
suggestions that wait in the admins' To review.
An admin previewing a member ("Viewing as") may open what the member may, and do nothing."""

from __future__ import annotations

import re
from typing import Any

from fastapi import Request
from fastapi.responses import Response

# the side menu's items a member sees (keys as in the shell's nav_items)
NAV = frozenset({"home", "action-plan", "brief", "sweep", "forecasts", "ontology", "dashboards"})

_UUID = r"[0-9a-fA-F-]{36}"
_FP = r"[^/]+"
# GET paths a member may open (each page then filters what it shows by the member's scope)
PAGES = tuple(
    re.compile(p)
    for p in (
        r"/home",
        r"/action-plan",
        r"/what-to-do",
        r"/brief",
        rf"/brief/{_UUID}",
        rf"/brief/{_UUID}/finding/{_FP}",
        rf"/brief/{_UUID}/pdf",
        r"/sweep",
        # 0.61.0: the Detailed Sweep report, counted over their part (the run view holds it)
        r"/sweep/report",
        rf"/sweep/finding/{_FP}",
        rf"/sweep/watch/{_FP}",
        r"/forecasts",
        r"/ontology",
        # 0.50 (Enterprise Edition): their own dashboards, those shared with them (their part)
        r"/dashboards",
        rf"/dashboards/{_UUID}",
        r"/ask",
        rf"/othor/turn/{_FP}",
        r"/account",
        r"/account/two-step(/off)?",  # 0.61: their own two-step sign-in
        r"/logo/[^/]+\.png",
        r"/tab-icon/[^/]+\.png",
    )
)
# actions a member may take: their own snooze, mute and undo; their chat; their name; a
# suggestion sent to the admins (a turn's Apply, for a member, sends it to To review)
ACTIONS = tuple(
    re.compile(p)
    for p in (
        rf"/sweep/finding/{_FP}/(snooze|mute|undo)",
        r"/othor/(reply|choose)",
        rf"/othor/turn/{_FP}/stop",
        r"/othor/turn/apply",
        r"/ask/[^/]+/(delete|restore)",
        r"/account/name",
        r"/account/two-step/(start|cancel|confirm|off)",
        r"/forecasts/view",
        # 0.50 (Members 3.0): a goal for their part, sent to the admins' To review
        r"/forecasts/suggest-goal",
        # 0.50: their own dashboard, drafted, applied and changed by them; Share and email sends
        # a suggestion to the admins' To review (othor_ee.discover.share_review)
        r"/dashboards/new",
        rf"/dashboards/{_UUID}/(card|view|apply|discard|undo|remove|rename|change|move|add|share|test)",
        r"/dashboards/[a-z0-9_-]+/mine",
    )
)
# Home's and the pages' side panels a member may open (the rest are admins'). Never "metric": the
# Business Model's number panel is the whole company's figure, chart, SQL and findings (0.61.10)
PANELS = frozenset({"", "othor", "finding", "forecast", "question", "questions", "add", "share"})
# while an admin previews a member, nothing may change; only leaving the preview
PREVIEW_ACTIONS = (re.compile(r"/people/view-as/exit"),)

OUTSIDE = "This isn’t part of what you cover."
SUGGEST_OFF = "Ask an admin to turn on suggestions for you."


def may_open(path: str, method: str, query: dict[str, str], scope: dict[str, Any] | None) -> bool:
    """Whether a member may make this request at all (the page still filters by their scope)."""
    path = path.rstrip("/") or "/"
    if method in ("GET", "HEAD"):
        if not any(p.fullmatch(path) for p in PAGES):
            return False
        if path == "/ontology" and not (scope or {}).get("can_suggest", True):
            return False
        return (query.get("panel") or "") in PANELS
    return any(p.fullmatch(path) for p in ACTIONS)


def may_act_in_preview(path: str, method: str) -> bool:
    if method in ("GET", "HEAD"):
        return True
    return any(p.fullmatch(path.rstrip("/")) for p in PREVIEW_ACTIONS)


def outside(
    request: Request, ctx: dict[str, Any], text: str = OUTSIDE, status: int = 404
) -> Response:
    """The calm one-line state (board d): in the app shell for a page, a quiet partial for htmx,
    404 either way (an out-of-scope object reads like a missing one)."""
    from othor.web.errors import is_htmx
    from othor.web.routes.auth import page

    if is_htmx(request):
        return page(request, "partials/outside.html", {"text": text}, status=status)
    first = request.url.path.strip("/").split("/", 1)[0]
    # a finding outside their part goes back to Sweep (the finding panel review, item 19)
    back = ("Back to Sweep", "/sweep") if first == "sweep" else ("Back to Home", "/home")
    nav = ctx.get("nav") or {"action-plan": "action-plan", "brief": "brief", "sweep": "sweep"}.get(
        first, ""
    )
    crumb = CRUMBS.get(first) or first.replace("-", " ").capitalize() or "Home"
    return page(
        request,
        "pages/outside.html",
        {**ctx, "nav": nav, "crumb": crumb, "text": text, "back": back},
        status=status,
    )


CRUMBS = {
    "forecasts": "Forecasts",
    "brief": "Morning Brief",
    "sweep": "Sweep",
    "action-plan": "Action plan",
    "data-spy": "Data Spy",
    "look-back": "Look back",
    "weekly-digest": "Weekly Digest",
    "signals": "External signals",
    "sources": "Data sources",
    "usage": "AI usage",
    "audit": "Audit log",
    "ontology": "Business Model",
    "big-picture": "Big Picture",
    "people": "People",
}


def about(area: str | None, where: list[str] | None) -> str:
    """ "This is about Sales · East, outside what you cover." when the thing names them."""
    what = " · ".join(x for x in (area, ", ".join(where or [])) if x)
    return f"This is about {what}, outside what you cover." if what else OUTSIDE


def about_finding(body: dict[str, Any], spec: dict[str, Any], view: dict[str, Any]) -> str:
    """A finding outside a member's part, in one answer for every such finding (the finding panel
    review, owner 7 Dec 2026, item 19): what it is about and what they cover. "This finding is
    about South. You cover Sales in North." """
    from othor.briefs.scope import areas_of, covers_line, in_view, numbers_of, only_of

    sl = body.get("slots") or {}
    metrics = spec.get("metrics", {})
    # two numbers, one of them another area's (0.61.19): that area, never the number
    beyond = [k for k in numbers_of(spec, body) if not in_view(view, "metric", k, spec)]
    ents = [e for e in body.get("entities") or [] if e not in metrics]
    area = (metrics.get(beyond[0] if beyond else body.get("metric")) or {}).get("area")
    what = (
        body.get("breakdown_value")
        or (sl.get("fall") or {}).get("name")
        or (ents or [None])[0]
        or area
    )
    mine = areas_of(view)
    areas = mine or []
    places = [v for vs in only_of(view).values() for v in vs]
    # never the name of a part outside theirs (tests/guards/test_member_scope.py: a North member
    # is never shown "South"): the kind of part it is instead ("another region")
    by = body.get("breakdown") or next(iter(only_of(view)), None)
    if what and places and what not in places and what != area:
        kind = (spec.get("breakdowns", {}).get(by) or {}).get("name") or by or "part"
        what = f"another {str(kind).lower()}"
    cover = " and ".join(areas) or ("every area" if mine is None else "")
    if not cover:  # single numbers only (Members 3.0)
        cover = covers_line(view)
        places = []
    you = f"You cover {cover}" + (f" in {' and '.join(places)}" if places else "") + "."
    head = f"This finding is about {what}." if what else "This finding is outside what you cover."
    return f"{head} {you}"


_BRIEF = re.compile(rf"/brief/({_UUID})(/.*)?")
_FINDING = re.compile(rf"/(?:sweep/finding|sweep/watch|brief/{_UUID}/finding)/([^/]+)(/.*)?")


def object_check(s: Any, path: str, view: dict[str, Any]) -> str | None:
    """A member asking for one object by its address: None when it's in their part, else the calm
    line to show (board d: "This is about Sales · East, outside what you cover."). Briefs by
    `othor.briefs.service.in_view`; findings by their latest stored row and `in_view`."""
    import uuid

    import sqlalchemy as sa

    from othor.briefs import service
    from othor.briefs.scope import in_view
    from othor.engine.models import Finding, Run
    from othor.ontology.models import Spec

    if (m := _BRIEF.fullmatch(path)) and not service.brief_in_view(s, uuid.UUID(m.group(1))):
        return OUTSIDE
    if m := _FINDING.fullmatch(path):
        row = s.execute(
            sa.select(Finding, Run.spec_id)
            .join(Run, Run.id == Finding.run_id)
            .where(Finding.fingerprint == m.group(1))
            .order_by(Run.number.desc())
            .limit(1)
        ).first()
        if row is None:
            return None  # the page's own "not there" answers it
        f, spec_id = row
        spec = s.scalars(sa.select(Spec.compiled).where(Spec.id == spec_id)).first() or {}
        body = dict(f.body or {})
        if not in_view(view, "finding", body, dict(spec)):
            return about_finding(body, dict(spec), view)
    return None


def numbers(spec: dict[str, Any], view: dict[str, Any]) -> list[dict[str, Any]]:
    """The Business Model a member reads: the numbers in their part (`scope.metric_in`), each
    with its area and the splits they see ("Region · North only"); a number none of their places
    limits reads "Whole company" (0.49.1), as People's Covers column says it."""
    from othor.briefs.scope import metric_in, only_of
    from othor.ontology.areas import label

    only = only_of(view)
    names = {k: str((b or {}).get("name") or k) for k, b in (spec.get("breakdowns") or {}).items()}
    rows = []
    for key, m in sorted(
        (spec.get("metrics") or {}).items(), key=lambda kv: str(kv[1].get("name") or kv[0])
    ):
        if m.get("status") not in (None, "active") or not metric_in(spec, view, key):
            continue
        add = next((a for a in view.get("adds") or [] if (a or {}).get("metric") == key), None)
        mine = only_of({"only": add.get("only")}) if add else only
        splits = [
            f"{names.get(b, b).capitalize()} · {', '.join(mine[b])} only"
            for b in m.get("breakdowns") or []
            if b in mine
        ] or ["Whole company"]
        rows.append(
            {
                "name": str(m.get("name") or key),
                "text": str(m.get("description") or ""),
                "area": label(m.get("area")) if m.get("area") else "",
                "splits": splits,
            }
        )
    return rows
