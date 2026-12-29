# SPDX-License-Identifier: Apache-2.0
"""Sweep (boards 5a–5f, 10i) and the finding panel (5b, 5c, 4f–4f3, 10p).

Pages read one run (the latest detecting run, or `?run=<number>` among the last seven) through
`sweep_view`, with the owner's snoozes and mutes applied as the overlay. Owner actions write a
row and an event and return to the page; the engine applies snoozes and mutes from the next
run. Every route is inside the company's tenant scope; another company's fingerprint is a 404.
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from othor.core import features, memo
from othor.core.events import record_event
from othor.core.localtime import local_date
from othor.core.numbers import N
from othor.core.paths import is_local
from othor.core.tenancy import tenant_scope
from othor.engine import holds, watches
from othor.engine.models import Run
from othor.web import sweep_view as sv
from othor.web.context import services
from othor.web.errors import render_limit
from othor.web.routes.auth import not_found, page
from othor.web.routes.pages import EMPTY, Owner, shell_ctx, signed_in
from othor.web.security import check_csrf

router = APIRouter(include_in_schema=False)
# the 404 (9a): what isn’t there, and one way back
GONE = (
    "There’s no such finding",
    ("Sweep", "/sweep"),
)
CSRF = [Depends(check_csrf)]
TABS = ("findings", "watching", "suppressed", "resolved")


def _today(request: Request, o: Owner) -> dt.date:
    return local_date(o.company, services(request).clock())


def _run(s: Session, number: int | None) -> Run | None:
    """The latest run, or any run by its number, however old (0.28.1: Sweep history opens them)."""
    if number is None:
        runs = sv.detecting_runs(s, 1)
        return runs[0] if runs else None
    return sv.run_by_number(s, number)


def _view(request: Request, s: Session, o: Owner, number: int | None) -> sv.RunView | None:
    run = _run(s, number)
    if run is None:
        return None
    return sv.load(s, services(request).settings, run, _today(request, o))


def _any_finding(request: Request, s: Session, o: Owner, rv: sv.RunView | None, fp: str) -> Any:
    """A finding of the run, else one of its smaller changes (0.42): Watch and Mute read either."""
    if rv is None:
        return None
    f = sv.finding(rv, fp)
    if f is None:
        from othor.web import smaller_view

        f = smaller_view.find(rv, s, _today(request, o), fp)
    return f


def _page_ctx(request: Request, s: Session, o: Owner, rv: sv.RunView, tab: str) -> dict[str, Any]:
    """Sweep, simplified (M15.2, the owner's design of 12 Nov 2026): the status strip, three
    numbers, the tabs; on Findings, every open finding then the detectors table."""
    base = f"/sweep?run={rv.run.number}"
    early = sv.first_days(rv, s)
    st = sv.strip(rv, s)
    # owner, 19 Nov 2026: the night's run is read the morning after, on the same date, so Sweep
    # says "today", not "tonight"; an earlier run by its day
    from othor.core import fmt

    today = _today(request, o)
    rd = rv.run.run_date
    when = (
        "today"
        if rd == today
        else "yesterday"
        if rd == today - dt.timedelta(days=1)
        else "on " + fmt.day_month(rd)
    )
    ctx: dict[str, Any] = {
        **shell_ctx(o, "sweep"),
        "rv": rv,
        "when": when,
        "run": rv.run.number,
        "summary": sv.summary(rv, s),
        "tabs": sv.tabs(rv, base),
        "tab": tab if tab in TABS else "findings",
        # each run as the header dates it, with its kind: two runs of one day read apart (#39)
        "strip": st,
        "strip_info": sv.strip_info(st),
        "history": sv.history_counts(rv),
        "findings": sv.finding_rows(rv, s),
        # 0.41: what passed with no money; from 0.61.0 the last group, open
        "also": sv.also_found(rv) if tab == "findings" else [],
        "early": early,
    }
    from othor.web import sweep_report as srp

    ctx |= {
        # 0.61.0: the findings by brief (the night's facts) and the detectors in two groups
        "groups": srp.brief_groups(rv, s, services(request).settings, ctx["findings"], ctx["also"])
        if tab == "findings"
        else {"groups": [], "also": []},
        "detectors": srp.detector_groups(rv, sv.detector_rows(rv, s), ctx["also"]),
        "watching": sv.watching(rv, s),
        "suppressed": sv.suppressed(rv, s),
        "resolved": sv.resolved(rv),
    }
    if features.BRIEFS:  # Add to a brief (10o): the banner after adding
        added = request.query_params.get("added")
        if added:
            from othor.briefs import service

            try:
                b = service.get(s, uuid.UUID(added))
            except ValueError:
                b = None
            ctx["added"] = b.name if b else None
    if rv.view is not None:  # Members 3.0: the lede says whose numbers it looks across
        from othor.briefs.scope import areas_of, only_of

        where = " and ".join(v for vs in only_of(rv.view).values() for v in vs)
        what = " and ".join(a.lower() for a in areas_of(rv.view) or [])
        whose = f"{where}’s" if where else "your"
        ctx["sweep_lede"] = (
            f"Looks across {whose} {what + ' ' if what else ''}numbers every night, for what no "
            "single report shows."
        )
    panel = request.query_params.get("panel")
    if panel == "history" and early:  # "Which numbers?" (the history note)
        ctx["history_panel"] = early
    return ctx


def _empty(request: Request, o: Owner) -> Response:
    title, empty, text = EMPTY["sweep"]
    return page(
        request,
        "pages/area_empty.html",
        {**shell_ctx(o, "sweep"), "title": title, "empty": empty, "text": text, "resume": None},
    )


@router.api_route("/runs/latest", methods=["GET", "HEAD"], include_in_schema=False)
def latest_run(request: Request, o: Owner = Depends(signed_in)) -> Response:
    """The stale-page check (9a, M11a): the newest finished run's number, in a header."""
    from othor.engine.models import Run

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        n = s.scalar(sa.select(sa.func.max(Run.number)).where(Run.status.in_(("done", "partial"))))
    return Response(
        status_code=204, headers={"X-Othor-Run": str(n or 0), "Cache-Control": "no-store"}
    )


@router.get("/sweep/history", response_class=HTMLResponse)
def history(request: Request, shown: int = 0, o: Owner = Depends(signed_in)) -> Response:
    """Every night since the first (0.28.1, owner 19 Nov 2026): a chart of the findings open
    each night, then the last 10 nights, newest first, each opening its Sweep; "Show older
    nights" adds 30 more in place."""
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        ctx = {
            **shell_ctx(o, "sweep"),
            "chart_spec": sv.history_chart(s),
            "first": sv.history_first(s),
            **sv.history_nights(s, min(max(shown, 0), 10_000)),
        }
        s.expunge_all()
    return page(request, "sweep/history.html", ctx)


@router.get("/sweep", response_class=HTMLResponse)
def sweep(
    request: Request,
    run: int | None = None,
    tab: str = "findings",
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    # 0.53 (speed): a read-only page; the night's words are made once (`othor.core.memo`)
    with svc.sf() as s, tenant_scope(o.company.id), memo.reading(s):
        rv = _view(request, s, o, run)
        if rv is None:
            return (
                _empty(request, o)
                if run is None
                else not_found(request, o.site, f"There’s no run #{run}", GONE[1])
            )
        ctx = _page_ctx(request, s, o, rv, tab)
        s.expunge_all()
    return page(request, "sweep/sweep.html", ctx)


@router.get("/sweep/report", response_class=HTMLResponse)
def report(request: Request, run: int | None = None, o: Owner = Depends(signed_in)) -> Response:
    """The Detailed Sweep report (0.61.0, the owner's preview J1 of 20 Dec 2026): every test of
    one night by where it stopped, read from the run's stored results (`sweep_report`). A member
    sees their part only (the run view holds it)."""
    from othor.web import sweep_report as srp

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id), memo.reading(s):
        rv = _view(request, s, o, run)
        if rv is None:
            return (
                _empty(request, o)
                if run is None
                else not_found(request, o.site, f"There’s no run #{run}", GONE[1])
            )
        ctx = {
            **shell_ctx(o, "sweep"),
            "report": srp.report(rv, s, svc.settings),
            "back": "/sweep" + (f"?run={rv.run.number}" if run is not None else ""),
            "run": rv.run.number,
        }
        s.expunge_all()
    return page(request, "sweep/report.html", ctx)


def over_of(request: Request) -> str | None:
    """The page a finding panel opened over when it isn't Sweep (the finding panel review, owner 7
    Dec 2026: Home, the Action plan, a forecast's page), from the X-Othor-Over header the panel's
    script sends: a path on this site only, where closing the panel returns."""
    v = (request.headers.get("x-othor-over") or "").strip()
    if not is_local(v) or "\\" in v or len(v) > 600:
        return None
    return v


def panel_only(request: Request) -> bool:
    """Whether to answer with the panel alone (the finding panel review, item 20): the panel's own
    script asks so (X-Othor-Panel: overlay) when the page under it stays as it is, or the panel
    opened over another page. Anything else (a refresh, a shared link, an action's redirect) gets
    the whole page."""
    return request.headers.get("x-othor-panel") == "overlay" or over_of(request) is not None


def member_outside(
    request: Request, s: Session, o: Owner, rv: sv.RunView, fp: str
) -> Response | None:
    """A member asking for a finding of the night outside their part (the finding panel review,
    item 19): one answer for every such finding, saying what it is about and what they cover,
    with the way back to Sweep. None when the run has no such finding (the page's 404)."""
    if rv.view is None:
        return None
    from othor.engine.models import Finding
    from othor.web import member

    row = s.scalars(
        sa.select(Finding).where(Finding.run_id == rv.run.id, Finding.fingerprint == fp)
    ).first()
    if row is None:
        return None
    text = member.about_finding(dict(row.body or {}), rv.compiled, rv.view)
    return member.outside(request, shell_ctx(o, "sweep"), text)


@router.get("/sweep/finding/{fp}", response_class=HTMLResponse)
def finding(
    request: Request,
    fp: str,
    run: int | None = None,
    tab: str = "finding",
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    # 0.53 (speed): a read-only page; the night's words are made once (`othor.core.memo`)
    with svc.sf() as s, tenant_scope(o.company.id), memo.reading(s):
        rv = _view(request, s, o, run)
        f = sv.finding(rv, fp) if rv else None
        if rv is not None and f is None:
            away = member_outside(request, s, o, rv, fp)
            if away is not None:
                return away
        if rv is None or f is None:
            return not_found(request, o.site, *GONE)
        over = over_of(request)
        if panel_only(request):  # the panel alone: the page under it stays as it is (item 20)
            ctx: dict[str, Any] = {
                **shell_ctx(o, "sweep"),
                "run": rv.run.number,
                "page_title": f"Sweep · {o.company.name}",
                "over": over,
                "nav": None,  # no menu in the response: no paused banner to look up (item 20)
            }
        else:
            ctx = _page_ctx(request, s, o, rv, "findings")
        ctx["panel"] = sv.panel(rv, s, f, tab)
        # Add to a brief, as a dialog (M15.3): its button is on the Finding tab only, so another
        # tab's response doesn't look up the briefs (the finding panel review, item 20)
        if features.BRIEFS and f["status"] == "open" and ctx["panel"].get("tab") == "finding":
            from othor.web import brief_view as bvw

            ctx["add_dialog"] = {
                "fp": fp,
                "title": (f.get("text") or {}).get("title", ""),
                "money": (f.get("text") or {}).get("money", ""),
                "options": bvw.add_options(s, services(request).settings, f),
            }
        s.expunge_all()
    if panel_only(request):
        return page(request, "sweep/panel_only.html", ctx)
    return page(request, "sweep/sweep.html", ctx)


@router.get("/sweep/finding/{fp}/result.csv", dependencies=[Depends(render_limit)])
def result_csv(
    request: Request, fp: str, run: int | None = None, o: Owner = Depends(signed_in)
) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        f = sv.finding(rv, fp) if rv else None
        if rv is None or f is None:
            return not_found(request, o.site, *GONE)
        body = sv.result_csv(rv, f)
    return PlainTextResponse(
        body,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{f["metric"]}-run{rv.run.number}.csv"'
        },
    )


@router.get("/sweep/run/{number}/log.json")
def run_log(request: Request, number: int, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, number)
        if rv is None:
            return not_found(request, o.site, f"There’s no run #{number}", GONE[1])
        doc = sv.run_log(rv, s)
    return Response(
        json.dumps(doc, indent=1, sort_keys=True, default=str),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="run-{number:04d}.json"'},
    )


@router.post("/sweep/run/{number}/replay", dependencies=CSRF)
def replay_run(
    request: Request, number: int, fp: str = Query(""), o: Owner = Depends(signed_in)
) -> Response:
    """Replay on demand (4f3): re-run from the stored inputs, write nothing but an event."""
    from othor.engine.context import EngineContext
    from othor.engine.replay import replay

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        run = _run(s, number)
        if run is None:
            return not_found(request, o.site, f"There’s no run #{number}", GONE[1])
        run_id = run.id
    ctx = EngineContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
    with tenant_scope(o.company.id):
        r = replay(ctx, run_id)
    with svc.sf() as s, tenant_scope(o.company.id):
        record_event(
            s,
            actor=str(o.viewer.id),
            action="run.replayed",
            object_type="run",
            object_id=run_id,
            after={"ok": r.ok, "output_hash": r.replayed_hash, "differences": len(r.diff)},
        )
        s.commit()
    back = f"/sweep/finding/{fp}?run={number}&tab=run" if fp else f"/sweep?run={number}"
    return RedirectResponse(back, 303)


def _hold(request: Request, o: Owner, fp: str, run: int | None, action: str) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        f = _any_finding(request, s, o, rv, fp)
        if rv is None or f is None:
            return not_found(request, o.site, *GONE)
        actor = str(o.viewer.id)
        # Members 2.0 (0.49): a member's snooze, mute and undo are their own (never the company's)
        mine = o.viewer.id if o.viewer.is_member else None
        raw = request.query_params.get("back")
        origin = raw if back_to(raw) else "sweep"
        # What to do (#110): an action that holds several findings holds them in one click
        also = [x for x in (request.query_params.get("also") or "").split(",") if x and x != fp]
        for one in [f, *(g for x in also if (g := sv.finding(rv, x)) is not None)]:
            if action == "snooze":
                holds.snooze(
                    s,
                    {**one, "title": (one.get("text") or {}).get("title")},
                    actor=actor,
                    today=_today(request, o),
                    origin=origin,
                    user_id=mine,
                )
            elif action == "mute":
                holds.mute(
                    s,
                    {**one, "title": (one.get("text") or {}).get("title")},
                    actor=actor,
                    origin=origin,
                    user_id=mine,
                )
            else:
                holds.undo(s, one["fingerprint"], actor=actor, now=svc.clock(), user_id=mine)
        s.commit()
        number = rv.run.number
    here = panel_url(request.query_params.get("panel"))
    if here:  # from the finding panel: it stays open, saying so (the finding panel review, item 7)
        return RedirectResponse(here, 303)
    back = back_to(request.query_params.get("back"))
    if back:  # Snooze and Mute from a brief card return to the brief (M15.3)
        return RedirectResponse(back, 303)
    tab = "findings" if action == "undo" else "suppressed"
    return RedirectResponse(f"/sweep?run={number}&tab={tab}", 303)


_PANEL_URL = (
    r"/(?:sweep|brief/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/finding/"
    r"[0-9a-zA-Z]{6,64}(?:\?[0-9A-Za-z=&%._-]{0,200})?"
)


def panel_url(value: str | None) -> str | None:
    """The finding panel an action came from, to return to with the panel open (the finding panel
    review, item 7): a finding panel's own address on Sweep or a brief only."""
    import re

    return value if value and re.fullmatch(_PANEL_URL, value) else None


def back_to(value: str | None) -> str | None:
    """Where a hold or a watch returns when it came from elsewhere: "brief-<uuid>" (M15.3),
    "action-plan" (or 0.33's "what-to-do") or "home" (#110) only, so `back` can never send the
    owner anywhere else."""
    import re

    if value and re.fullmatch(
        r"brief-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value
    ):
        return f"/brief/{value[6:]}"
    if value in ("action-plan", "what-to-do"):  # the Action plan (#110), its 0.33 name too
        return "/action-plan"
    if value == "home":  # Home's action plan card
        return "/home"
    if value == "smaller":  # Sweep › Smaller changes (0.42)
        return "/sweep/smaller"
    return None


@router.post("/sweep/finding/{fp}/snooze", dependencies=CSRF)
def snooze(
    request: Request, fp: str, run: int | None = None, o: Owner = Depends(signed_in)
) -> Response:
    return _hold(request, o, fp, run, "snooze")


@router.post("/sweep/finding/{fp}/mute", dependencies=CSRF)
def mute(
    request: Request, fp: str, run: int | None = None, o: Owner = Depends(signed_in)
) -> Response:
    return _hold(request, o, fp, run, "mute")


@router.post("/sweep/finding/{fp}/undo", dependencies=CSRF)
def undo(
    request: Request, fp: str, run: int | None = None, o: Owner = Depends(signed_in)
) -> Response:
    return _hold(request, o, fp, run, "undo")


@router.post("/sweep/finding/{fp}/pause", dependencies=CSRF)
def known_pause(
    request: Request,
    fp: str,
    run: int | None = None,
    until: str = Form(...),
    reason: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    """Add a known pause (10p): the owner's own entry, applied to the Ontology as a known
    pattern on the entity until a date; Sweep stops testing it from the next run."""
    from othor.ontology import service

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        f = sv.finding(rv, fp) if rv else None
        if rv is None or f is None or f["detector"] != "missing_records" or not f.get("entities"):
            return not_found(request, o.site, *GONE)
        try:
            end = dt.date.fromisoformat(until)
        except ValueError:
            return RedirectResponse(f"/sweep/finding/{fp}?run={rv.run.number}", 303)
        name = f["entities"][0]
        start = dt.date.fromisoformat((f.get("slots") or {}).get("last") or f["window"][0])
        today = _today(request, o)
        key = "pause_" + "".join(c if c.isalnum() else "_" for c in name.lower())[:40]
        body = {
            "name": (reason.strip() or f"{name} paused")[:200],
            "window": {"kind": "range", "start": start.isoformat(), "end": end.isoformat()},
            "entity": name,
            "answered_on": today.isoformat(),
        }
        service.apply(
            s,
            [service.put("known_pattern", key, body, {"from": "sweep", "finding": fp})],
            actor=str(o.viewer.id),
            reason=f"Known pause added from Sweep for {name}",
        )
        s.commit()
        number = rv.run.number
    return RedirectResponse(f"/sweep/finding/{fp}?run={number}", 303)


@router.get("/sweep/watch/{fp}", response_class=HTMLResponse)
def watch_new(
    request: Request,
    fp: str,
    run: int | None = None,
    threshold: str | None = None,
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        f = _any_finding(request, s, o, rv, fp)
        if rv is None or f is None:
            return not_found(request, o.site, *GONE)
        ctx = _page_ctx(request, s, o, rv, "findings")
        ctx.update(_watch_ctx(rv, f, threshold, request.query_params.get("back")))
        ctx["watch_from"]["number"] = next(
            (c["number"] for c in ctx["findings"] if c["fp"] == fp), ""
        )
        s.expunge_all()
    return page(request, "sweep/sweep.html", ctx)


def _watch_ctx(
    rv: sv.RunView, f: dict[str, Any], threshold: str | None, back: str | None
) -> dict[str, Any]:
    """What sweep/_watch.html needs: the draft, the finding it came from, and where Close and
    Start watching go (#110: the brief, What to do or Home it was opened from)."""
    thr = sv.watch_threshold(rv, f, threshold) if threshold else None
    to = back_to(back)
    return {
        "watch": sv.watch_draft(rv, f, thr),
        "watch_from": {"number": "", "label": (f.get("text") or {}).get("label", f["detector"])},
        "watch_back": to,
        "watch_back_key": back if to else None,
        "run": rv.run.number,
    }


def watch_panel(request: Request, s: Session, o: Owner, back: str) -> dict[str, Any] | None:
    """Watch this in place on another page (0.33.1, owner's approved design): a brief, Home or
    What to do shows the panel when its address says ?panel=watch&fp=…&run=…, and Close and
    Start watching stay there. None when the address doesn't ask for it or the finding is gone."""
    q = request.query_params
    if q.get("panel") != "watch" or not q.get("fp"):
        return None
    try:
        number = int(q.get("run") or "")
    except ValueError:
        number = None
    rv = _view(request, s, o, number)
    f = _any_finding(request, s, o, rv, str(q["fp"]))
    if rv is None or f is None:
        return None
    return _watch_ctx(rv, f, q.get("threshold"), back)


@router.post("/sweep/watch/{fp}/start", dependencies=CSRF)
def watch_start(
    request: Request,
    fp: str,
    run: int | None = None,
    threshold: str = Form(...),
    owner: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        f = _any_finding(request, s, o, rv, fp)
        thr = sv.watch_threshold(rv, f, threshold) if rv is not None and f is not None else None
        if rv is None or f is None:
            return not_found(request, o.site, *GONE)
        draft = sv.watch_draft(rv, f, thr)
        if draft is None or thr is None:
            return RedirectResponse(f"/sweep/watch/{fp}?run={rv.run.number}", 303)
        names = draft.owners
        who = owner if owner in names else draft.owner
        watches.create(
            s,
            label=draft.label,
            indicator=draft.indicator,
            threshold=thr,
            direction=draft.direction,
            owner_name=who,
            since=_today(request, o),
            actor=str(o.viewer.id),
            from_finding=fp,
        )
        s.commit()
        number = rv.run.number
    back = back_to(request.query_params.get("back"))
    if back:  # started from a brief, What to do or Home (#110): back there, where it now says so
        return RedirectResponse(back, 303)
    return RedirectResponse(f"/sweep?run={number}&tab=watching", 303)


@router.post("/sweep/watching/{wid}/stop", dependencies=CSRF)
def watch_stop(
    request: Request, wid: uuid.UUID, run: int | None = None, o: Owner = Depends(signed_in)
) -> Response:
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        w = holds.stop_watch(s, wid, actor=str(o.viewer.id), now=svc.clock())
        if w is None:
            return not_found(request, o.site, *GONE)
        s.commit()
    q = f"?run={run}&tab=watching" if run else "?tab=watching"
    return RedirectResponse(f"/sweep{q}", 303)


# --- Smaller changes (0.42, owner 25 Nov 2026) --------------------------------------------------


def _smaller_href(number: int | None, show: str = "all") -> str:
    q = [f"run={number}"] if number else []
    if show and show != "all":
        q.append(f"show={show}")
    return "/sweep/smaller" + ("?" + "&".join(q) if q else "")


def _when(rd: dt.date, today: dt.date) -> str:
    """The night as Sweep says it (owner, 19 Nov 2026): "today", "yesterday" or "on 1 Nov"."""
    from othor.core import fmt

    if rd == today:
        return "today"
    if rd == today - dt.timedelta(days=1):
        return "yesterday"
    return "on " + fmt.day_month(rd)


def _smaller_ctx(
    request: Request, s: Session, o: Owner, rv: sv.RunView, show: str
) -> dict[str, Any]:
    from othor.ontology import service as ontology
    from othor.web import smaller_view as smv

    spec = rv.compiled
    today = _today(request, o)
    every, on_hold = smv.rows(rv, s, today, sv.series_of(rv))
    c = smv.counts(every)
    show = show if show in dict(smv.CHIPS) else "all"
    # a money link applied since the run (here or on the Business Model): the row says it's sized
    # from the next night instead of suggesting it again
    linked = {
        r.key: str(((r.body or {}).get("at_stake") or {}).get("metric") or "")
        for r in ontology.active(s, ["metric"])
        if (r.body or {}).get("at_stake")
    }
    for row in every:
        to = linked.get((row.get("link") or {}).get("metric") or "")
        if to:
            row["linked"] = smv.name_of(spec, to)
    when = _when(rv.run.run_date, today)
    return {
        "run": rv.run.number,
        "when": when,
        "night": rv.run.run_date,
        "floor": smv.floor_text(spec),
        "outside_on": smv.has_outside(),
        "counts": c,
        "count_items": [
            (
                N.show(N.count(c["all"])),
                ("smaller change " if c["all"] == 1 else "smaller changes ") + when,
            )
        ]
        + [(N.show(N.count(c[k])), label) for k, label in smv.COUNT_LABELS if c[k]],
        "show": show,
        "rows": smv.shown(every, show),
        "on_hold": on_hold,
        "chips": [
            {
                "name": "show",
                "value": k,
                "label": f"{label} {N.count(c[k])}",
                "on": k == show,
            }
            for k, label in smv.CHIPS
            if k == "all" or c[k] or k == show
        ],
        "back_key": "smaller",
        "here": _smaller_href(rv.run.number, show),
    }


@router.get("/sweep/smaller", response_class=HTMLResponse)
def smaller(
    request: Request,
    run: int | None = None,
    show: str = "all",
    o: Owner = Depends(signed_in),
) -> Response:
    """Real changes the night found that aren't in the briefs (`smaller_view`): under the floor,
    with no money linked, or good news, and a plug-in's Outside rows; filter chips in place; Watch
    opens in place over it (?panel=watch)."""
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        if rv is None and run is not None:
            return not_found(request, o.site, f"There’s no run #{run}", GONE[1])
        ctx: dict[str, Any] = {**shell_ctx(o, "sweep"), "rows": [], "run": None, "show": "all"}
        if rv is not None:
            ctx.update(_smaller_ctx(request, s, o, rv, show))
            wp = watch_panel(request, s, o, "smaller")
            if wp:
                ctx.update(wp)
        s.expunge_all()
    return page(request, "sweep/smaller.html", ctx)


@router.post("/sweep/smaller/show", dependencies=CSRF)
def smaller_show(
    request: Request,
    run: int | None = None,
    value: str = Form("all"),
    o: Owner = Depends(signed_in),
) -> Response:
    """A filter chip: the same page, the choice kept in the address."""
    from othor.web import smaller_view as smv

    return RedirectResponse(_smaller_href(run, value if value in dict(smv.CHIPS) else "all"), 303)


@router.post("/sweep/smaller/link", dependencies=CSRF)
def smaller_link(
    request: Request,
    run: int | None = None,
    show: str = Query("all"),
    metric: str = Form(...),
    to: str = Form(...),
    o: Owner = Depends(signed_in),
) -> Response:
    """Link to money (Othor AI's suggestion, applied by the owner, rule 6): the number's
    `at_stake` becomes the suggested ₹ number, one new Business Model version (undo from its
    history); the night sizes its changes from the next run. Only what code suggests for a row on
    this page is accepted."""
    from othor.ontology import service as ontology
    from othor.ontology.compiler import compile_version
    from othor.web import smaller_view as smv

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        rv = _view(request, s, o, run)
        rec = next((r for r in ontology.active(s, ["metric"]) if r.key == metric), None)
        if rv is None or rec is None:
            return not_found(request, o.site, *GONE)
        spec = rv.compiled
        if to not in smv.offered_links(rv, s, _today(request, o), metric) or (
            (rec.body or {}).get("at_stake")
        ):
            return RedirectResponse(_smaller_href(rv.run.number, show), 303)
        body = {**(rec.body or {}), "at_stake": {"metric": to}}
        v = ontology.apply(
            s,
            [ontology.put("metric", metric, body, {"from": "smaller_changes"})],
            actor=str(o.viewer.id),
            reason=(
                f"Money link for {smv.name_of(spec, metric)}: {smv.name_of(spec, to)} "
                "(from Sweep › Smaller changes)"
            ),
        )
        if v is not None:
            compile_version(s, o.company, actor=str(o.viewer.id))
        s.commit()
        number = rv.run.number
    return RedirectResponse(_smaller_href(run and number, show), 303)
