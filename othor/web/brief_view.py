# SPDX-License-Identifier: Apache-2.0
"""The Morning Brief's pages (4d, 4d0, 4d1, 4h, 10j, 10l): one stored issue, as the run made it.

Every number on the page comes from the issue the run wrote (`brief_issue.body`); the page never
recomputes one. The words are the template's, or the model's rewrite when it passed the
numbers guard. "N more in Sweep" reads the same overlay as Sweep, so the counts agree within the
day. A snoozed item stays in the issue it was made in, marked; a sent brief isn't changed.
"""

from __future__ import annotations

import datetime as dt
import functools
import uuid
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

import sqlalchemy as sa
from markupsafe import Markup
from sqlalchemy.orm import Session

from othor import figures
from othor.briefs import service, shown_issue
from othor.briefs.models import Brief, BriefIssue
from othor.briefs.words import card_title, reworded, words_note
from othor.briefs.words import shown as shown_words
from othor.charts.spec import ChartSpec
from othor.core import fmt
from othor.core.config import Settings
from othor.core.numbers import N
from othor.engine.finding_charts import shown as load_chart
from othor.engine.ledger import step_label
from othor.engine.models import DETECTING_KINDS, Run, RunStep
from othor.jobs.models import Job
from othor.ontology.models import Spec
from othor.web import sweep_view as sv
from othor.web.context import ROLE_LABELS


@dataclass
class BriefView:
    brief: Brief
    briefs: list[Brief]
    issue: BriefIssue | None
    run: Run | None
    body: dict[str, Any]
    words: dict[str, str]
    previous: dt.date | None  # the issue before this one (‹ Yesterday)
    failed: dict[str, Any] | None  # a failed run in place of today's issue (4h)
    more_in_sweep: int
    spec_version: int | None
    # the day's newest issue: a Run again now makes a newer one, the 06:00 one stays (v0.11)
    latest_of_day: bool = True
    # the (i) Words row: from templates, or how many sentences Othor AI reworded (#124)
    words_note: str = "from templates"
    reworded: tuple[int, int] = (0, 0)  # (sentences reworded, sentences)
    # brief rules 14 (owner, 7 Dec 2026): "5 more in Sweep · 1 worse · 1 good news"; empty for an
    # issue made before, which keeps "N more found last night, not in this brief"
    more_line: str = ""


def _chart(raw: str | None) -> ChartSpec | None:
    return load_chart(raw) if raw else None


def issues(s: Session, brief: Brief) -> list[BriefIssue]:
    return list(
        s.scalars(
            sa.select(BriefIssue)
            .where(BriefIssue.brief_id == brief.id)
            .order_by(BriefIssue.date.desc(), BriefIssue.created_at.desc())
        )
    )


def card_issue(
    s: Session, brief: Brief, body: dict[str, Any], run: Run | None
) -> BriefIssue | None:
    """The issue a brief's card shows: tonight's, or for a Weekly or Monthly brief on a night it
    isn't made, its latest (M15.7c). A rerun with no issue of its own for the brief shows that
    day's latest issue (21 Nov 2026: the card said "No issue yet" beside the 06:00 issue)."""
    from othor.briefs.schedule import PERIODIC, kind

    if run is None:
        return None
    got = s.scalars(
        sa.select(BriefIssue).where(BriefIssue.brief_id == brief.id, BriefIssue.run_id == run.id)
    ).first()
    if got is None and run.kind == "rerun":
        got = s.scalars(
            sa.select(BriefIssue)
            .where(BriefIssue.brief_id == brief.id, BriefIssue.date == run.run_date)
            .order_by(BriefIssue.created_at.desc())
            .limit(1)
        ).first()
    if got is None and kind(body) in PERIODIC:
        got = s.scalars(
            sa.select(BriefIssue)
            .where(BriefIssue.brief_id == brief.id, BriefIssue.date <= run.run_date)
            .order_by(BriefIssue.date.desc(), BriefIssue.created_at.desc())
            .limit(1)
        ).first()
    return got


def next_line(body: dict[str, Any], run: Run) -> str:
    """'Weekly · Mondays · next Mon 23 Nov' for a card showing an earlier issue (M15.7c)."""
    from othor.briefs.schedule import label, next_on

    nxt = next_on(body, run.run_date + dt.timedelta(days=1))
    return f"{label(body)} · next {fmt.date_short(nxt)}"


def _failed_after(s: Session, issue: BriefIssue | None) -> dict[str, Any] | None:
    """The latest nightly run, if it failed after the shown issue was made (no brief today)."""
    last = s.scalars(
        sa.select(Run).where(Run.kind == "nightly").order_by(Run.number.desc()).limit(1)
    ).first()
    if last is None or last.status != "failed":
        return None
    if issue is not None and issue.date >= last.run_date:
        return None
    step = s.scalars(
        sa.select(RunStep)
        .where(RunStep.run_id == last.id, RunStep.status == "failed")
        .order_by(RunStep.ordinal)
    ).first()
    return {
        "run": last.number,
        "date": last.run_date,
        "step": step_label(step.name) if step else "",
        "error": (step.error or "") if step else "",
    }


def load(
    s: Session,
    settings: Settings,
    brief_id: uuid.UUID | None,
    date: dt.date | None,
    today: dt.date,
    issue_id: uuid.UUID | None = None,
) -> BriefView | None:
    """A brief and one of its issues: the latest, the one for `date`, or exactly `issue_id`
    (a signed link names its issue, never a date)."""
    briefs = service.active(s)
    if not briefs:
        return None
    brief = briefs[0] if brief_id is None else next((b for b in briefs if b.id == brief_id), None)
    if brief is None:
        return None
    all_ = issues(s, brief)
    if issue_id is not None:
        issue = next((i for i in all_ if i.id == issue_id), None)
        if issue is None:
            return None
        date = issue.date
    else:
        # #96: a brief created today has no issue until its first morning
        latest = all_[0] if all_ else None
        issue = latest if date is None else next((i for i in all_ if i.date == date), None)
    if date is not None and issue is None:
        return None
    failed = _failed_after(s, issue) if date is None else None
    previous = None
    latest_of_day = True
    if issue is not None:
        previous = next((i.date for i in all_ if i.date < issue.date), None)
        latest_of_day = next(i for i in all_ if i.date == issue.date).id == issue.id
    run = s.scalars(sa.select(Run).where(Run.id == issue.run_id)).one() if issue else None
    # fixes 0.42.1: as shown today (a finding's words in text version 2, good news apart)
    body = shown_issue.load(s, settings, issue) if issue else {}
    prose = shown_issue.prose(s, issue)  # #217: the sources by their own names
    more = int(body.get("more_in_sweep") or 0)
    tags = body.get("more")
    version = None
    if run is not None:
        rv = sv.load(s, settings, run, today)
        if rv is not None:  # the overlay: snoozes and mutes the owner set today
            live = figures.open_findings(rv.shown)
            open_ = {f["fingerprint"] for f in live}
            mine = {i["fingerprint"] for i in body.get("items") or []}
            more = max(rv.counts["findings"] - len(mine & open_), 0)
            if isinstance(tags, dict):  # the same overlay as the count, so they agree
                from othor.briefs.assemble import more_tags

                tags = more_tags([{**f, "status": "open"} for f in live], mine)
        spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one()
        version = int(spec.compiled.get("ontology_version") or 0) or None
    return BriefView(
        brief=brief,
        briefs=briefs,
        issue=issue,
        run=run,
        body=body,
        words=shown_words(body, prose),
        previous=previous,
        failed=failed,
        more_in_sweep=more,
        spec_version=version,
        latest_of_day=latest_of_day,
        words_note=words_note(body, prose),
        reworded=reworded(body, prose),
        more_line=figures.more_line(more, tags) if isinstance(tags, dict) else "",
    )


def _drawable(c: ChartSpec | None) -> bool:
    """A chart worth a card: bars or categories, or a line with at least two points. A new
    company's one-month spark is a single dot (#59, 14 Nov 2026)."""
    if c is None:
        return False
    if c.categories:
        return True
    return any(len(sr.points) >= 2 for sr in c.series)


def lead_chart_raw(body: dict[str, Any] | None, *, quiet: bool = False) -> str | None:
    """The stored chart `lead_chart` picks, as stored (its JSON), so a page can keep the drawn
    chart for it (Home review #10: `card_svg`)."""
    body = body or {}
    if quiet or not body.get("items"):
        return None
    # the demo review (21 Dec 2026): the top item's own chart or none of the items', so a card
    # never draws one finding's chart under another's headline; else the first headline tile
    for i in [*(body.get("items") or [])[:1], *(body.get("tiles") or [])]:
        raw = i.get("chart")
        if raw and _drawable_raw(raw):
            return str(raw)
    return None


@functools.lru_cache(maxsize=512)
def _drawable_raw(raw: str) -> bool:
    return _drawable(_chart(raw))


@functools.lru_cache(maxsize=256)
def _card_svg(raw: str, currency: str, width: int, height: int) -> str:
    from othor.charts.svg import render_svg
    from othor.core import fmt

    with fmt.money_style(currency):
        spec = _chart(raw)
        return render_svg(spec, (width, height)) if spec is not None else ""


def card_svg(raw: str | None, currency: str, width: int = 240, height: int = 152) -> Markup | None:
    """A card's chart drawn once and kept (Home review #10, owner 7 Dec 2026): the same stored
    chart in the same currency draws the same SVG, so a visit takes the drawn one instead of
    drawing it again. Kept in this process only, by the chart's own stored JSON."""
    if not raw:
        return None
    svg = _card_svg(raw, currency, width, height)
    return Markup(svg) if svg else None  # noqa: S704 - our own SVG


@functools.lru_cache(maxsize=256)
def _band_dots(raw: str) -> str:
    from othor.charts.dots import render_dots

    spec = _chart(raw)
    return render_dots(spec) if spec is not None and _drawable(spec) else ""


def band_dots(body: dict[str, Any] | None, lead: str | None, *, quiet: bool = False) -> Markup:
    """Home's band (owner, 31 Dec 2026): the chart of the very finding its headline names, in
    dots (`charts.dots`), or nothing: never another item's or a tile's."""
    items = (body or {}).get("items") or []
    top = next((i for i in items if lead and str(i.get("fingerprint")) == lead), None)
    raw = None if quiet or top is None else top.get("chart")
    return Markup(_band_dots(str(raw)) if raw else "")  # noqa: S704 - our own SVG


def lead_chart(body: dict[str, Any] | None, *, quiet: bool = False) -> ChartSpec | None:
    """A card's visual: the top-ranked item's chart, else the first headline tile's spark; one
    with too few points to draw a line is skipped. A quiet issue (or one with no items) has no
    chart, so every quiet card shows the Quiet day mark (#64, owner 14 Nov 2026)."""
    body = body or {}
    if quiet or not body.get("items"):
        return None
    for i in [*(body.get("items") or [])[:1], *(body.get("tiles") or [])]:
        if i.get("chart") and _drawable(c := _chart(i["chart"])):
            return c
    return None


def tiles(bv: BriefView) -> list[dict[str, Any]]:
    return [shown_tile(t) for t in bv.body.get("tiles") or []]


# the tile colour rule (owner, 11 Nov 2026; M15.3): text and sparkline by how far outside its band
EMPHASIS_ROLE = {"clear": "negative", "edge": "edge", "in": "muted"}


def shown_tile(t: dict[str, Any]) -> dict[str, Any]:
    """A stored tile as shown: red only for a clear move, dark with a ring just outside its band,
    grey in band (`tiles.emphasis`); the stored body is unchanged."""
    from dataclasses import replace

    from othor.briefs.tiles import emphasis

    e = emphasis(t)
    spark = _chart(t.get("chart"))
    role = EMPHASIS_ROLE.get(e, t.get("role", "neutral"))
    if e and spark is not None and spark.series:
        line = {"clear": "negative", "edge": "edge"}.get(e, "neutral")
        spark = replace(spark, series=(replace(spark.series[0], role=line), *spark.series[1:]))
    return {**t, "role": role, "emphasis": e, "spark": spark}


def items(bv: BriefView) -> list[dict[str, Any]]:
    out = []
    for i in bv.body.get("items") or []:
        out.append(
            {**i, "chart_spec": _chart(i.get("chart")), "change_tag": sv._change(i["change"])}
        )
    return out


def also_items(bv: BriefView, s: Session | None = None) -> list[dict[str, Any]]:
    """Brief rules 18 (0.61.0): the issue's "Also worth a look" cards, as `items` makes the
    others; a two-systems card carries its Home question (`confirm`: its id, the two "X is right"
    replies, or the answer once given), read now, so an answer shows in place."""
    out = [
        {**i, "chart_spec": _chart(i.get("chart")), "change_tag": sv._change(i.get("change") or "")}
        for i in bv.body.get("also_items") or []
    ]
    if s is None:
        return out
    from othor.ontology.models import Question

    fps = [f"finding:{i['fingerprint']}" for i in out if i.get("kind") == "confirm"]
    if not fps:
        return out
    qs = {
        q.fingerprint: q
        for q in s.scalars(
            sa.select(Question).where(
                Question.fingerprint.in_(fps), Question.kind == "needs_confirmation"
            )
        )
    }
    from othor.briefs.shown_issue import source_names

    for i in out:
        q = qs.get(f"finding:{i['fingerprint']}")
        if i.get("kind") == "confirm" and q is not None:
            # each side by the source's name, never its key (0.53); the reply sent is the
            # question's own ("erp_db is right"), as Home sends it
            names = source_names(s, q.company_id)
            i["confirm"] = {
                "qid": str(q.id),
                "replies": [
                    {"value": r, "label": _said(_name(r.removesuffix(" is right"), names))}
                    for r in q.quick_replies or []
                    if r.endswith(" is right")
                ],
                # stored as the side ("erp_db"), said as the reply was ("The ERP is right")
                "answer": _said(_name(q.answer_text, names)) if q.status == "answered" else None,
            }
    return out


def _name(side: str | None, names: dict[str, str]) -> str:
    from othor.core import fmt

    a = str(side or "").removesuffix(" is right")
    return fmt.upper_first(names.get(a, a)) if a else ""


def _said(answer: str | None) -> str:
    a = str(answer or "")
    return a if a.endswith(" is right") or not a else f"{a} is right"


def is_good_news(i: dict[str, Any]) -> bool:
    """An item its number's good direction reads as good news (0.40)."""
    return figures.is_good_news(i)


def groups(items_: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(Needs attention, Good news) (fixes 0.42.1, a partner's brief of 27 Nov 2026): good news is
    not something that needs attention; it has its own small group after it, in rank order."""
    return [i for i in items_ if not is_good_news(i)], [i for i in items_ if is_good_news(i)]


def since_line(bv: BriefView) -> str:
    """'2 new · 1 worse · 1 open · 1 good news': the issue's own since counts in words
    (`figures.since`, what its boxes and email show; 0.48)."""
    return figures.since_line(bv.body)


def early(bv: BriefView) -> list[dict[str, Any]]:
    """Tiles still building history (10j)."""
    return [t for t in bv.body.get("tiles") or [] if t["comparison"]["kind"] == "history"]


def stale_banner(s: Session, bv: BriefView) -> dict[str, str] | None:
    """10l: which numbers in this issue are from a source the run couldn't read, that source, and
    since when. Drawn from the issue's own stale list, not its tiles: a stale number needn't be a
    headline tile. Names and dates come from the spec and the series' last good day."""
    keys = list(bv.body.get("stale") or [])
    if not keys or bv.run is None:
        return None
    from othor.connectors.models import Source
    from othor.engine.models import SeriesMeta

    row = s.scalars(sa.select(Spec).where(Spec.id == bv.run.spec_id)).first()
    spec = dict(row.compiled) if row else {}
    metrics = spec.get("metrics", {})
    names = [str(metrics.get(k, {}).get("name") or k) for k in keys]
    srcs = sorted({x for k in keys for x in (metrics.get(k, {}).get("sources") or [])})
    last = [
        m.last_good_at
        for m in s.scalars(sa.select(SeriesMeta).where(SeriesMeta.metric.in_(keys)))
        if m.last_good_at
    ]
    since = max(last) if last else None
    are = "is" if len(names) == 1 else "are"
    shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    lead = f"{shown} {are} from {fmt.date_short(since)}" if since else f"{shown} {are} stale"
    href = "/sources"
    if len(srcs) == 1:
        src = s.scalars(sa.select(Source).where(Source.name == srcs[0])).first()
        if src is not None:
            href = f"/sources?panel=reconnect&s={src.id}"
    return {"lead": lead, "source": ", ".join(srcs), "href": href}


def sources_line(s: Session, bv: BriefView) -> list[dict[str, Any]]:
    """Each source the run read, by its own name, and the day its data runs to (4d1's info line),
    from the run's steps; never its key or the read's clock time (fixes 0.42.1)."""
    if bv.run is None:
        return []
    from othor.mail.delivery import source_reads

    return source_reads(s, bv.run)


# --- the briefs page (4a, 4b) -------------------------------------------------------------------


GRAIN_WORD = {"day": "daily", "week": "weekly", "month": "monthly"}


def scope_text(spec: dict[str, Any], body: dict[str, Any]) -> str:
    sc = body.get("scope") or {}
    names = spec.get("metrics", {})
    metrics = sc.get("metrics")
    areas = sc.get("areas")
    if metrics:
        out = ", ".join(str(names.get(m, {}).get("name") or m) for m in metrics[:3]) + (
            f" and {len(metrics) - 3} more" if len(metrics) > 3 else ""
        )
    elif areas is not None:  # 4d4: the areas this brief's findings come from
        out = (
            ", ".join(areas[:3]) + (f" and {len(areas) - 3} more" if len(areas) > 3 else "")
        ) or "No area"
    else:
        out = "Whole company"
    left = [v for vals in (sc.get("exclude") or {}).values() for v in vals]
    if left:
        out += " · " + ", ".join(left) + " left out"
    return out


def listing(s: Session, settings: Settings) -> dict[str, Any]:
    run = s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()
    spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one() if run else None
    compiled = dict(spec.compiled) if spec else {}
    tests = figures.tests_of_run(settings, run)
    cards = []
    for b in figures.briefs(s):
        v = service.current(s, b)
        body = v.body if v else {}
        issue = card_issue(s, b, body, run)
        n = figures.recipients(s, b.id)
        ask = ((issue.body.get("ask") or {}) if issue else {}).get("to")
        cards.append(
            {
                "id": b.id,
                "name": b.name,
                "default": b.is_default,
                "title": card_title(issue.body, issue.title) if issue else "",
                "item_count": len(issue.body.get("items") or []) if issue else 0,
                "quiet": bool(issue and issue.quiet),
                "scope": scope_text(compiled, body),
                "recipients": int(n or 0),
                "ask": ask
                or (body.get("ask_owner") if body.get("ask_owner") != "top_item" else ""),
                "time": body.get("time", "06:00"),
                "ready": issue is not None,
                # 0.29.4: made at creation from last night's results, not yet a scheduled issue
                "made_now": bool(issue is not None and issue.status == "created"),
                "chart": lead_chart(issue.body, quiet=issue.quiet) if issue else None,
            }
        )
    return {
        "run": run,
        "tests": tests,
        "cards": cards,
        "first": bool(run and run.number <= 2),
        "sent_at": first_sent(s, run) if run else None,
    }


def first_sent(s: Session, run: Run) -> Any:
    """When this run's briefs went out: the first brief email sent (M15.3, "Sent today 06:00")."""
    from othor.mail.models import Delivery

    return s.scalar(
        sa.select(sa.func.min(Delivery.sent_at))
        .join(BriefIssue, BriefIssue.id == Delivery.brief_issue_id)
        .where(BriefIssue.run_id == run.id, Delivery.kind == "brief", Delivery.status == "sent")
    )


def held(s: Session, today: dt.date) -> dict[str, str]:
    """{fingerprint: "Snoozed until 20 Nov" | "Muted"}: the owner's holds, shown on a brief's
    cards (the stored brief keeps its items; M15.3)."""
    from othor.engine import holds

    snoozes, mutes = holds.active(s, today)
    out = {m["fingerprint"]: "Muted" for m in mutes if m.get("fingerprint")}
    for x in snoozes:
        out[x["fingerprint"]] = f"Snoozed until {fmt.day_month(dt.date.fromisoformat(x['until']))}"
    return out


def recipient_count(s: Session, brief_id: Any) -> int:
    return figures.recipients(s, brief_id)


def watch_since(
    s: Session, body: dict[str, Any], settings: Settings | None = None, run: Run | None = None
) -> dict[str, Any]:
    """{watch id: the day it first breached} for the brief's Watching line (M15.3), as the run
    that made the issue evaluated it (`figures.breached_since`; 0.48: never a later night's, so
    an old brief keeps its date and Sweep's run of that night agrees)."""
    del s
    wanted = {str(w.get("id")) for w in body.get("watching") or []}
    if not wanted or settings is None or run is None:
        return {}
    from othor.engine.store import RunFiles, read_json

    out = read_json(RunFiles(settings.runs_dir(run.company_id), run.id).outputs_json) or {}
    return {
        str(w["id"]): d
        for w in (out.get("sweep") or {}).get("watches") or []
        if str(w.get("id")) in wanted and (d := figures.breached_since(w, run.run_date))
    }


def sent_to(s: Session, issue_id: Any) -> tuple[Any, int]:
    """(first sent time, recipients sent) for one issue: "sent 06:00 to 3" (M15.3)."""
    from othor.mail.models import Delivery

    row = s.execute(
        sa.select(sa.func.min(Delivery.sent_at), sa.func.count()).where(
            Delivery.brief_issue_id == issue_id,
            Delivery.kind == "brief",
            Delivery.status == "sent",
        )
    ).one()
    return row[0], int(row[1] or 0)


# --- the archive (4e, 4e1) ----------------------------------------------------------------------


def months(s: Session) -> list[dt.date]:
    got = sorted({i.date.replace(day=1) for i in s.scalars(sa.select(BriefIssue))}, reverse=True)
    return got


def archive(
    s: Session, brief_id: uuid.UUID | None, month: dt.date | None, today: dt.date
) -> dict[str, Any]:
    """Every issue by date, with the failed nights in place (4e); month counts."""
    from othor.core.models import Event

    briefs = {b.id: b for b in service.active(s)}
    q = sa.select(BriefIssue).order_by(BriefIssue.date.desc(), BriefIssue.created_at.desc())
    if brief_id is not None:
        q = q.where(BriefIssue.brief_id == brief_id)
    rows: list[dict[str, Any]] = []
    # one row per brief and day (owner, 16 Nov 2026): the latest issue; the day's earlier runs
    # (06:00 and each Run again now) open from its row in place
    day_row: dict[tuple[uuid.UUID, dt.date], dict[str, Any]] = {}
    runs = {r.id: r for r in s.scalars(sa.select(Run))}
    for i in s.scalars(q):
        if month and i.date.replace(day=1) != month:
            continue
        if i.brief_id not in briefs:
            continue
        r = runs.get(i.run_id)
        if (key := (i.brief_id, i.date)) in day_row:
            day_row[key]["earlier"].append(
                {"run": r.number if r else None, "issue": i.id, "at": fmt.clock(i.created_at)}
            )
            continue
        # Run again now's issue (v0.11)
        rerun = i.status == "rerun"
        day_row[key] = row = {
            "date": i.date,
            "brief": briefs[i.brief_id].name,
            "brief_id": i.brief_id,
            "title": i.title,
            "item_count": len(i.body.get("items") or []),
            "tests": figures.tests_run(i.body),
            "run": r.number if r else None,
            "stale": bool(i.body.get("stale")),
            "rerun": rerun,
            "issue": None,
            "earlier": [],
            "failed": False,
        }
        rows.append(row)
    for r in runs.values():
        if r.kind != "nightly" or r.status != "failed":
            continue
        if month and r.run_date.replace(day=1) != month:
            continue
        rows.append(
            {
                "date": r.run_date,
                "brief": "",
                "title": "",
                "item_count": 0,
                "tests": 0,
                "run": r.number,
                "failed": True,
                "rerun": False,
                "stale": False,
            }
        )
    rows.sort(key=lambda x: (x["date"], not x["failed"], x["run"] or 0), reverse=True)
    window = [r for r in runs.values() if r.kind == "nightly" and (today - r.run_date).days < 31]
    ok = [r for r in window if r.status in ("done", "partial")]
    replays = [
        e
        for e in s.scalars(sa.select(Event).where(Event.action == "run.replayed"))
        if e.object_id in {str(r.id) for r in window}
    ]
    identical = {e.object_id for e in replays if (e.after or {}).get("ok")}
    issues = [r for r in rows if not r["failed"]]
    return {
        "rows": rows,
        "stats": {
            "briefs": len(issues),
            "brief_kinds": len({r["brief"] for r in issues}),
            "runs_ok": len(ok),
            "runs": len(window),
            "promoted": sum(r["item_count"] for r in issues),
            "replayed": len({e.object_id for e in replays}),
            "identical": len(identical),
        },
        "briefs": list(briefs.values()),
    }


def failed_run(s: Session, number: int) -> dict[str, Any] | None:
    """Why a run failed (4e1): its steps, the first failure and what it stopped."""
    r = s.scalars(sa.select(Run).where(Run.number == number)).first()
    if r is None or r.status != "failed":
        return None
    steps = list(
        s.scalars(sa.select(RunStep).where(RunStep.run_id == r.id).order_by(RunStep.ordinal))
    )
    first = next((st for st in steps if st.status == "failed"), None)
    latest = s.scalar(sa.select(sa.func.max(Run.number)))
    job = s.scalars(sa.select(Job).where(Job.id == r.job_id)).first() if r.job_id else None
    return {
        "number": r.number,
        # Re-run now (8c, M11a): only the latest run; a later run is chained after this one
        "can_rerun": r.number == latest and r.kind == "nightly",
        "rerunning": job is not None and job.status in ("queued", "running"),
        "date": r.run_date,
        "briefs": [b.name for b in service.active(s)],
        "step": step_label(first.name) if first else "",
        "error": (first.error or "") if first else "",
        "steps": [{"name": st.name, "status": st.status} for st in steps],
        "phases": _phases(s, r),
        "facts": _run_facts(s, r, first),
    }


def _run_facts(s: Session, r: Run, first: RunStep | None) -> list[tuple[str, str]]:
    """The failed run's facts (4e1): when it started and stopped, at which step, spec, image."""
    from othor.core.localtime import local_now
    from othor.core.models import Company

    company = s.scalars(sa.select(Company).where(Company.id == r.company_id)).one()
    spec = s.scalars(sa.select(Spec).where(Spec.id == r.spec_id)).first()

    def at(t: dt.datetime | None) -> str:
        return fmt.time_hm(local_now(company, t).time(), seconds=True) if t else ""

    ended = r.ended_at or (first.ended_at if first else None)
    stop = " · ".join(
        x for x in (at(ended), f"while {step_label(first.name)}" if first else "") if x
    )
    rid = str(r.id)
    return [
        ("Run id", f"{rid[:4]}…{rid[-2:]}"),
        ("Started", at(r.started_at)),
        ("Stopped", stop),
        ("Spec", f"v{spec.ontology_version}" if spec else ""),
        ("Image", str(r.image_version or "")),
    ]


def _phases(s: Session, run: Run) -> list[Any]:
    from othor.web.run_view import phases

    return phases(s, run)


# --- Edit brief (4d2–4d6) and Add a headline number (4d5) ---------------------------------------


@dataclass
class EditView:
    brief: Brief
    version: int
    changed: str  # "v3 · last changed 28 Oct by Uday"
    draft: dict[str, Any]
    tab: str
    options: dict[str, list[str]]
    owners: list[dict[str, Any]]
    goals: list[dict[str, Any]]
    headline: list[dict[str, Any]]
    totals: list[dict[str, Any]]
    effect: str
    preview_title: str
    dirty: bool
    reply: str
    families: list[dict[str, Any]]
    q: str
    recipients: list[Any]
    floor: str
    on_options: list[tuple[str, str]] = dc_field(default_factory=list)  # M15.7c: Weekly/Monthly
    areas: list[dict[str, Any]] = dc_field(default_factory=list)  # 4d4: Findings come from


def _last_run(s: Session) -> Run | None:
    return s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()


def run_parts(s: Session, settings: Settings) -> tuple[Run, dict[str, Any], Any] | None:
    """The last sealed run, its compiled spec and its files (previews read them)."""
    from othor.engine.store import RunFiles

    run = _last_run(s)
    if run is None:
        return None
    spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one()
    return run, dict(spec.compiled), RunFiles(settings.runs_dir(run.company_id), run.id)


def families(spec: dict[str, Any], q: str, headline: list[str]) -> list[dict[str, Any]]:
    """Metrics grouped by family, filtered by the search (4d5): name, key or family."""
    groups: dict[str, list[dict[str, Any]]] = {}
    ql = q.strip().lower()
    for k, m in sorted(spec.get("metrics", {}).items(), key=lambda kv: str(kv[1].get("name"))):
        name = str(m.get("name") or k)
        fam = str(m.get("family") or k)
        if ql and ql not in name.lower() and ql not in k and ql not in fam:
            continue
        groups.setdefault(fam, []).append(
            {
                "key": k,
                "name": name,
                "grain": m.get("grain") or "month",
                "active": m.get("status") == "active",
                "added": k in headline,
                "source": str(m.get("source_label") or "").split(" · ")[-1],
            }
        )
    names = spec.get("metrics", {})
    return [
        {
            "family": str((names.get(f) or {}).get("name") or f.replace("_", " ").capitalize()),
            "metrics": ms,
        }
        for f, ms in sorted(groups.items())
    ]


def edit_view(
    s: Session,
    settings: Settings,
    brief: Brief,
    draft: dict[str, Any] | None,
    tab: str,
    *,
    reply: str = "",
    q: str = "",
    today: dt.date,
) -> EditView | None:
    from othor.briefs import edit, step
    from othor.briefs.models import BriefVersion, Recipient
    from othor.briefs.schedule import on_options as schedule_on_options
    from othor.briefs.tiles import tile
    from othor.engine.store import read_json
    from othor.engine.sweep_text import money
    from othor.web import run_cache

    parts = run_parts(s, settings)
    v = service.current(s, brief)
    if parts is None or v is None:
        return None
    run, spec, files = parts
    by_metric = run_cache.by_metric(files.series)  # each tile reads its own metric (M15.1)
    options = run_cache.scope_options(spec, files.series)
    saved = edit.clean(dict(v.body), spec, options)
    body = edit.clean(draft if draft is not None else saved, spec, options)
    context = read_json(files.inputs / "context.json") or {}
    record = (context.get("forecasts") or {}).get("of_record") or []
    fc = read_json(files.outputs / "forecasts.json") or {}
    goals_now = fc.get("goals_shown") or fc.get("goals") or []  # as the brief reads them
    rows = []
    for m in body["headline"]:
        t = tile(spec, m, list(by_metric.get(m, ())), record, goals_now, run.run_date)
        meta = spec["metrics"].get(m) or {}
        rows.append(
            {
                "key": m,
                "name": meta.get("name") or m,
                "how": f"{GRAIN_WORD.get(meta.get('grain') or 'month', 'monthly')} · "
                + (t["comparison"]["text"].split(" · ")[-1] if t else "no value yet"),
                "today": t["value"] if t else "—",
            }
        )
    dirty = body != saved
    effect, title_now = "", ""
    if dirty:
        points = run_cache.points(files.series)  # the run's index, not the file (25 Nov 2026)
        before = step.preview(
            files,
            spec,
            run.run_date,
            {**saved, "id": str(brief.id), "number": v.number, **_default(brief)},
            points,
        )
        after = step.preview(
            files,
            spec,
            run.run_date,
            {**body, "id": str(brief.id), "number": v.number + 1, **_default(brief)},
            points,
        )
        effect = edit.effect(before, after)
        title_now = str(after.get("title") or "")
    by = s.scalars(
        sa.select(BriefVersion)
        .where(BriefVersion.brief_id == brief.id)
        .order_by(BriefVersion.number.desc())
    ).first()
    when = by.created_at if by else brief.created_at
    who = _who(s, (by.created_by if by else "") or "system")
    return EditView(
        brief=brief,
        version=v.number,
        changed=f"v{v.number} · last changed {fmt.day_month(when.date())} by {who}",
        draft=body,
        tab=tab if tab in (*edit.TABS, "add") else "question",
        options=options,
        owners=list(spec.get("owners") or []),
        goals=list(spec.get("forecast", {}).get("goals") or []),
        headline=rows,
        totals=edit.in_scope_totals(
            spec, [p for m in body["headline"] for p in by_metric.get(m, ())], body
        ),
        effect=effect,
        preview_title=title_now,
        dirty=dirty,
        reply=reply,
        families=families(spec, q, body["headline"]) if q or tab == "add" else [],
        q=q,
        recipients=list(
            s.scalars(
                sa.select(Recipient)
                .where(
                    Recipient.brief_id == brief.id,
                    Recipient.status.in_(("active", "unsubscribed", "bounced")),
                )
                .order_by(Recipient.created_at)
            )
        ),
        floor=money(spec.get("detectors", {}).get("materiality_inr", "500000")),
        on_options=schedule_on_options(body["schedule"]),
        areas=edit.area_rows(spec, body.get("scope") or {}),
    )


# --- New brief (4c, 4c1, 4c2) and suggested briefs (4b) ----------------------------------------


def numbers_text(n: int) -> str:
    """The headline numbers' count, never empty: "1 number", "6 numbers" (v0.11)."""
    return f"{N.count(n)} number{'' if n == 1 else 's'}"


def role_shown(role: str | None) -> str | None:
    """A recipient's role as People words it: the super admin's row, stored "Owner" before
    0.61, reads "Super admin" (17 Dec 2026); any other role is the words typed for it."""
    return ROLE_LABELS.get((role or "").strip().lower(), role) if role else role


def _owner_note(o: dict[str, Any] | None, spec: dict[str, Any] | None = None) -> str:
    """'Head of Sales, owns Orders, Customer': each owned thing by its plain name (fixes
    0.42.1), never a stored key."""
    if not o:
        return ""
    from othor.ontology.areas import owned_name

    sp = spec or {}
    metrics = {k: str(m.get("name") or k) for k, m in (sp.get("metrics") or {}).items()}
    bds = {k: str(b.get("name") or k) for k, b in (sp.get("breakdowns") or {}).items()}
    rules = {
        str(r["key"]): str(r.get("text") or "") for r in sp.get("rules") or [] if r.get("text")
    }
    pats = {
        str(p["key"]): str(p.get("short") or p.get("name") or "")
        for p in sp.get("suppressions") or []
    }
    pats = {k: v for k, v in pats.items() if v}
    areas = [owned_name(str(a), metrics, bds, rules, pats) for a in o.get("areas") or []]
    return ", ".join(
        x for x in (str(o.get("role") or ""), "owns " + ", ".join(areas) if areas else "") if x
    )


def draft_rows(
    spec: dict[str, Any],
    body: dict[str, Any],
    options: dict[str, list[str]],
    issue: dict[str, Any],
) -> list[dict[str, str]]:
    """The draft as the New brief table reads it (v0.11, #28): Question · Scope · Numbers ·
    Ask today · Schedule · First sent to, each a value and a quieter note, and the line a
    row's Change puts in the Change anything box (empty: no Change)."""
    names = spec.get("metrics", {})
    sc = body.get("scope") or {}
    exclude = sc.get("exclude") or {}
    if sc.get("metrics"):
        scope = ", ".join(str(names.get(m, {}).get("name") or m) for m in sc["metrics"])
    elif exclude:
        kept = [
            v for b, vals in options.items() if b in exclude for v in vals if v not in exclude[b]
        ]
        scope = (", ".join(kept) + " only") if kept else "Whole company"
    else:
        scope = "Whole company"
    left = [v for vals in exclude.values() for v in vals]
    head = [str(names.get(m, {}).get("name") or m) for m in body.get("headline") or []]
    owners = {o["name"]: o for o in spec.get("owners") or []}
    ask = body.get("ask_owner") or "top_item"
    today = issue.get("ask") or {}
    if ask == "top_item":
        who = "The owner of the top item"
        note = ", ".join(x for x in (today.get("to"), today.get("role")) if x)
        note = f"today: {note}" if note else ""
    else:
        who, note = ask, _owner_note(owners.get(ask), spec)
    from othor.briefs.schedule import label as schedule_label

    when = schedule_label(body)
    return [
        {"k": "Question", "v": body.get("question", ""), "n": "", "fill": "Ask instead: "},
        {
            "k": "Scope",
            "v": scope,
            "n": ("leaves out " + ", ".join(left)) if left else "nothing left out",
            "fill": "Only ",
        },
        {
            "k": "Numbers",
            "v": " · ".join(head) if head else "None yet",
            "n": numbers_text(len(head)),
            "fill": "Add ",
        },
        {"k": "Ask today", "v": who, "n": note, "fill": "Ask "},
        {
            "k": "Schedule",
            "v": f"{when} · {fmt.clock(str(body.get('time') or '06:00'))}",
            "n": "",
            "fill": "Send on ",
        },
        {"k": "First sent to", "v": "You", "n": "add recipients after it’s created", "fill": ""},
    ]


def change_examples(
    spec: dict[str, Any], body: dict[str, Any], options: dict[str, list[str]]
) -> list[str]:
    """Up to 3 one-line changes the draft can take, from its own lists: a breakdown value to
    keep, a number it doesn't have yet, weekdays or every day."""
    out = []
    left = (body.get("scope") or {}).get("exclude") or {}
    for b, vals in options.items():
        keep = [v for v in vals if v not in left.get(b, [])]
        if len(keep) > 1:
            out.append(f"Only {keep[0]}")
            break
    metrics = spec.get("metrics", {})
    head = set(body.get("headline") or [])
    for k in spec.get("order") or sorted(metrics):
        m = metrics.get(k, {})
        if k not in head and m.get("status") == "active":
            out.append(f"Add {m.get('name') or k}")
            break
    out.append("Weekdays only" if body.get("schedule") in (None, "daily") else "Every day")
    return out[:3]


def _default(brief: Any) -> dict[str, Any]:
    """The default brief keeps the whole company in a preview, as in the run (scope.focus)."""
    return {"default": True} if getattr(brief, "is_default", False) else {}


def new_preview(
    s: Session, settings: Settings, draft: dict[str, Any], tomorrow: dt.date | None = None
) -> dict[str, Any] | None:
    """Tomorrow's brief from last night's data (4c1): the run's own function on the draft, and
    the draft as a table (v0.11)."""
    from othor.briefs import edit, step
    from othor.engine import sweep_text
    from othor.web import run_cache

    parts = run_parts(s, settings)
    if parts is None:
        return None
    run, spec, files = parts
    options = run_cache.scope_options(spec, files.series)
    body = edit.clean(draft, spec, options)
    issue = step.preview(
        files,
        spec,
        run.run_date,
        {**body, "id": "draft", "number": 0},
        run_cache.points(files.series),
    )
    day = tomorrow or run.run_date + dt.timedelta(days=1)
    return {
        "draft": body,
        "issue": issue,
        "kicker": f"{body['name']} · {fmt.date_short(day)}",
        "tiles": [{**t, "spark": _chart(t.get("chart"))} for t in issue.get("tiles") or []][:3],
        "top_items": [
            {
                **i,
                "n": f"{int(i.get('rank') or n):02d}",
                "label": sweep_text.shown_label(i.get("label")),  # 0.47.1: plain words
            }
            for n, i in enumerate((issue.get("items") or [])[:2], start=1)
        ],
        "rows": draft_rows(spec, body, options, issue),
        "examples": change_examples(spec, body, options),
        "numbers": numbers_text(len(body["headline"])),
    }


# where a suggested brief's reasons came from (brief_suggest's `from`), as step 1's cards say it
_FROM = {
    "goals": "From your goal",
    "your message": "From your business",
    "sweep": "From last night’s Sweep",
    "ontology": "From your Business Model",
}


def ask_cards(s: Session, settings: Settings, suggested: list[Any]) -> list[dict[str, Any]]:
    """Step 1's "Suggested for <company>" (v0.11): up to 3 questions, each with where it came
    from. The suggested briefs first (their `from` and first reason); then, by rule from last
    night's spec, a goal and a comparison across a breakdown. Nothing here is a model's number."""
    from othor.briefs.assemble import default_version
    from othor.web import run_cache

    out: list[dict[str, Any]] = []
    for g in suggested[:3]:
        frm = [str(x) for x in (g.draft or {}).get("from") or []]
        lead = _FROM.get(frm[0].lower(), f"From {frm[0]}") if frm else "Suggested"
        why = (g.evidence or [""])[0]
        out.append(
            {"q": g.question, "from": " · ".join(x for x in (lead, why) if x), "id": str(g.id)}
        )
    parts = run_parts(s, settings) if len(out) < 3 else None
    if parts is None:
        return out
    _, spec, files = parts
    asked = {c["q"].lower() for c in out}
    metrics = spec.get("metrics", {})
    rules: list[dict[str, Any]] = []
    for goal in spec.get("forecast", {}).get("goals", [])[:1]:
        name = str(goal.get("name") or goal.get("key"))
        rules.append({"q": f"Are we on track for {name}?", "from": f"From your goal · {name}"})
    head = default_version(spec)["headline"]
    options = run_cache.scope_options(spec, files.series)
    for b, vals in options.items():
        if len(vals) >= 2 and head:
            label = str((spec.get("breakdowns") or {}).get(b, {}).get("name") or b).lower()
            what = str(metrics.get(head[0], {}).get("name") or head[0])
            what = fmt.lower_first(what)  # not DSO, not TiO2
            q = (
                f"How do {vals[0]} and {vals[1]} compare on {what}?"
                if len(vals) == 2
                else f"Which {label} is behind on {what}?"
            )
            rules.append({"q": q, "from": f"From your business · {N.count(len(vals))} {label}s"})
            break
    for r in rules:
        if len(out) < 3 and r["q"].lower() not in asked:
            out.append({**r, "id": ""})
    return out


def suggestions(s: Session) -> list[Any]:
    from othor.briefs.models import SuggestedBrief

    return list(
        s.scalars(
            sa.select(SuggestedBrief)
            .where(SuggestedBrief.status == "shown")
            .order_by(SuggestedBrief.created_at)
            .limit(3)
        )
    )


# --- Add to a brief (10o) and "Also in today's briefs" (5a) ------------------------------------


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def add_options(s: Session, settings: Settings, f: dict[str, Any]) -> list[dict[str, Any]]:
    """Each brief: does its scope cover the finding, and where would it rank tomorrow (the
    run's own function on last night's data, with the finding added)."""
    from othor.briefs import edit, step
    from othor.briefs.scope import finding_in
    from othor.engine.findings import pattern_of
    from othor.ontology.compiler.api import canonical
    from othor.web import run_cache

    parts = run_parts(s, settings)
    if parts is None:
        return []
    run, spec, files = parts
    options = run_cache.scope_options(spec, files.series)
    pat = pattern_of(f)
    names = spec.get("metrics", {})
    out = []
    for b in service.active(s):
        v = service.current(s, b)
        if v is None:
            continue
        body = edit.clean(dict(v.body), spec, options)
        today = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == b.id, BriefIssue.run_id == run.id)
        ).first()
        n_today = len(today.body.get("items") or []) if today else 0
        mine = {i["fingerprint"] for i in (today.body.get("items") or [])} if today else set()
        row: dict[str, Any] = {
            "id": b.id,
            "name": b.name,
            "scope": scope_text(spec, body),
            "item_count": n_today,
            "added": pat in body["pinned"],
            "in_today": f["fingerprint"] in mine,
        }
        if not finding_in(spec, body.get("scope") or {}, f):
            what = str(names.get(f["metric"], {}).get("name") or f["metric"]).lower()
            row["blocked"] = f"Doesn’t cover {what} · add the area in Edit brief first"
        else:
            version = {
                **body,
                "pinned": [*body["pinned"], pat],
                "id": str(b.id),
                "number": v.number,
                **_default(b),
            }

            def ranked(version: dict[str, Any] = version) -> list[str]:
                # which items and their order never read the run's points (they draw the
                # tiles, charts and What's ahead), so none are made here: building every point
                # of the run cost the panel's first view ~1.2 s on othor.ai (0.61, speed;
                # tests/web/test_add_options_points.py holds the two rankings equal)
                after = step.preview(files, spec, run.run_date, version, [])
                return [i["fingerprint"] for i in after.get("items") or []]

            # the same on every load of the page while the run and the brief stand (#151)
            key = ("add_options", str(run.id), canonical(version))
            fps = list(run_cache.memo(files.series, key, ranked))
            if f["fingerprint"] in fps:
                at = fps.index(f["fingerprint"]) + 1
                pushed = n_today >= 4 and not row["in_today"]
                row["tomorrow"] = f"Tomorrow: ranks {_ordinal(at)}" + (
                    "; item 4 moves to “more in Sweep”" if pushed else f"; {len(fps)} items"
                )
        out.append(row)
    first = next((r for r in out if not r.get("blocked") and not r["added"]), None)
    if first is not None:
        first["default"] = True
    return out


def fp_briefs(s: Session, run: Run) -> dict[str, str]:
    """{finding fingerprint: the first brief tonight that carries it} (Sweep's "In <brief>")."""
    out: dict[str, str] = {}
    for b in service.active(s):
        i = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == b.id, BriefIssue.run_id == run.id)
        ).first()
        if i is None:
            continue
        for it in i.body.get("items") or []:
            out.setdefault(it["fingerprint"], b.name)
    return out


def in_todays_briefs(s: Session, run: Run) -> dict[str, Any]:
    """Every brief's items tonight, once each (5a's "Also in today's briefs · 4")."""
    from othor.core import memo

    return memo.get(s, ("in_todays_briefs", run.id), lambda: _in_todays_briefs(s, run))


def _in_todays_briefs(s: Session, run: Run) -> dict[str, Any]:
    titles: dict[str, str] = {}
    first: Brief | None = None
    bs = service.active(s)
    # every brief's issue tonight in one query (Home review #10)
    got: dict[Any, BriefIssue] = {}
    for i in s.scalars(
        sa.select(BriefIssue)
        .where(BriefIssue.brief_id.in_([b.id for b in bs] or [None]), BriefIssue.run_id == run.id)
        .order_by(BriefIssue.created_at)
    ):
        got.setdefault(i.brief_id, i)
    for b in bs:
        i = got.get(b.id)
        if i is None:
            continue
        first = first or b
        for it in i.body.get("items") or []:
            titles.setdefault(it["fingerprint"], it["title"])
    return {"fps": set(titles), "titles": list(titles.values()), "brief": first}


def _who(s: Session, raw: str) -> str:
    """Who last changed a brief, by first name (0.35: a person is written by id; older versions
    carry their email); the night's own versions read "Othor AI"."""
    from othor.core import actors
    from othor.core.models import AppUser

    a = actors.parse(raw)
    if a.kind not in (actors.USER, actors.OTHOR_AI):
        return "Othor AI"
    if a.email:
        return actors.first_name(a.email)
    u = (
        s.scalars(sa.select(AppUser).where(AppUser.id == uuid.UUID(a.user_id))).first()
        if a.user_id
        else None
    )
    name = actors.first_name((u.name or u.email) if u else "")
    if a.kind == actors.OTHOR_AI:
        return f"Othor AI (asked by {name})" if name else "Othor AI"
    return name or "Othor AI"


# --- Share (0.42, docs/plans/brief-share.md) -----------------------------------------------------

SHARE_JOB = "deliver:share:"  # Send now's and Send today's only's dedupe keys start with it


@dataclass
class ShareRow:
    id: uuid.UUID
    name: str
    email: str
    role: str
    status: str  # active · once · unsubscribed · bounced
    how: str  # "email · role · Got today’s · 6:00 AM IST"
    new: bool = False


@dataclass
class ShareView:
    brief: Brief
    subtitle: str  # "Emailed every day at 6:00 AM IST"
    rows: list[ShareRow]
    count: int  # active recipients
    suggestion: Any  # othor.briefs.share.Suggestion | None
    delivery: dict[str, Any]  # schedule, on, time, email_format
    on_options: list[tuple[str, str]]
    issue_id: uuid.UUID | None  # what Send now would send: today's newest issue
    foot: str
    can_send: bool
    sending: int  # people a Send now or one-off is still going to
    pending: list[uuid.UUID]  # active recipients who haven't had today's issue
    body: dict[str, Any] = dc_field(default_factory=dict)  # the current version's body


def share_job_key(issue_id: uuid.UUID, ids: list[uuid.UUID]) -> str:
    """One Send now per issue and set of people: a second press queues nothing."""
    import hashlib

    h = hashlib.sha256(",".join(sorted(str(i) for i in ids)).encode()).hexdigest()[:16]
    return f"{SHARE_JOB}{issue_id}:{h}"


def today_issues(s: Session, brief_id: uuid.UUID, today: dt.date) -> list[BriefIssue]:
    """Today's issues of a brief, newest first (a Run again now makes a newer one)."""
    return list(
        s.scalars(
            sa.select(BriefIssue)
            .where(
                BriefIssue.brief_id == brief_id,
                BriefIssue.date == today,
                BriefIssue.status != "failed",
            )
            .order_by(BriefIssue.created_at.desc())
        )
    )


def _delivered(
    s: Session, issue_ids: list[uuid.UUID]
) -> tuple[dict[uuid.UUID, tuple[str, Any]], set[str]]:
    """({recipient: (status, sent_at)} for today's issues, the recipient ids Share sent to)."""
    from othor.core.models import Event
    from othor.mail.models import Delivery

    if not issue_ids:
        return {}, set()
    got: dict[uuid.UUID, tuple[str, Any]] = {}
    for rid, status, at in s.execute(
        sa.select(Delivery.recipient_id, Delivery.status, Delivery.sent_at)
        .where(
            Delivery.brief_issue_id.in_(issue_ids),
            Delivery.kind == "brief",
            Delivery.status.in_(("sent", "bounced")),
        )
        .order_by(Delivery.created_at)
    ):
        if rid is not None and rid not in got:
            got[rid] = (status, at)
    via: set[str] = set()
    for after in s.scalars(
        sa.select(Event.after).where(
            Event.action.in_(("brief.share_sent", "brief.sent_once")),
            Event.object_id.in_([str(i) for i in issue_ids]),
        )
    ):
        via.update(str(x) for x in (after or {}).get("ids") or [])
    return got, via


def _sending(s: Session, issue_ids: list[uuid.UUID]) -> int:
    n = 0
    for iid in issue_ids:
        for payload in s.scalars(
            sa.select(Job.payload).where(
                Job.kind == "deliver",
                Job.dedupe_key.like(f"{SHARE_JOB}{iid}:%"),
                Job.status.in_(("queued", "running")),
            )
        ):
            n += len((payload or {}).get("only") or [])
    return n


def _suggestion(
    s: Session, settings: Settings, brief: Brief, today_body: dict[str, Any], today: dt.date
) -> Any:
    """Othor AI's one suggested recipient, by code (othor.briefs.share.suggest): the Business
    Model's owners, this week's items of the brief, the members. Names only, no rows."""
    from othor.briefs import share
    from othor.briefs.models import Recipient
    from othor.core.models import AppUser, Membership

    parts = run_parts(s, settings)
    owners = list((parts[1] if parts else {}).get("owners") or [])
    week = s.scalars(
        sa.select(BriefIssue.body).where(
            BriefIssue.brief_id == brief.id,
            BriefIssue.date > today - dt.timedelta(days=7),
            BriefIssue.date <= today,
        )
    ).all()
    items = [it for b in week for it in (b or {}).get("items") or []]
    members = [
        share.Person(str(n or ""), str(e))
        for n, e in s.execute(
            sa.select(AppUser.name, AppUser.email).join(
                Membership, Membership.user_id == AppUser.id
            )
        )
    ]
    rows = s.scalars(sa.select(Recipient)).all()
    on_brief = [
        share.Person(r.name, r.email, role_shown(r.role), r.status)
        for r in rows
        if r.brief_id == brief.id
    ]
    return share.suggest(
        ask_to=str((today_body.get("ask") or {}).get("to") or "") or None,
        owners=owners,
        week_items=items,
        members=members,
        on_brief=on_brief,
        with_a_brief={r.email for r in rows if r.status == "active"},
    )


def _row_state(r: Any, sent: tuple[str, Any] | None, via: set[str]) -> str | None:
    """What a row says after the email and role; None hides the row (a one-off of another day)."""
    if r.status == "once":
        if str(r.id) not in via:
            return None  # a one-off shows on the day it was sent only; the row stays stored
        if sent and sent[0] == "sent":
            return f"Sent once · today {fmt.clock(sent[1])}"
        return "Sent once"
    if r.status == "unsubscribed":
        at = f" · {fmt.date_short(r.unsubscribed_at.date())}" if r.unsubscribed_at else ""
        return "Unsubscribed" + at
    if r.status == "bounced":
        at = f" · {fmt.date_short(r.bounced_at.date())}" if r.bounced_at else ""
        return f"Bounced{at} · emails to this address fail"
    return ""


def _foot(company: Any, today_issue: bool, sending: int, pending: list[str], count: int) -> str:
    if not company.email_delivery:
        return "Email is off in Settings"
    if not today_issue:
        return "No issue to send today"
    if sending:
        return f"Sending to {N.count(sending)}…"
    if len(pending) == 1:
        return f"{pending[0]} hasn’t had today’s brief"
    if pending:
        return f"{N.count(len(pending))} people haven’t had today’s brief"
    if count == 0:
        return "No one gets this brief yet"
    return "Everyone here has today’s brief"


def share_view(
    s: Session,
    settings: Settings,
    company: Any,
    brief: Brief,
    today: dt.date,
    new: set[str] | None = None,
) -> ShareView | None:
    """The Share panel: recipients and whether each has today's issue, Othor AI's suggestion,
    the Delivery fields (the current version's), and what Send now would do."""
    from othor.briefs import share
    from othor.briefs.models import Recipient
    from othor.briefs.schedule import clean_on, kind
    from othor.briefs.schedule import on_options as schedule_on_options

    v = service.current(s, brief)
    if v is None:
        return None
    body = dict(v.body)
    sched = kind(body)
    delivery = {
        "schedule": sched,
        "on": clean_on(sched, body.get("on")),
        "time": str(body.get("time") or "06:00"),
        "email_format": "full" if body.get("email_format") == "full" else "simple",
    }
    issues_today = today_issues(s, brief.id, today)
    ids = [i.id for i in issues_today]
    got, via = _delivered(s, ids)
    recipients = s.scalars(
        sa.select(Recipient)
        .where(Recipient.brief_id == brief.id, Recipient.status != "removed")
        .order_by(Recipient.created_at, Recipient.email)
    ).all()
    order = {"active": 0, "once": 1, "unsubscribed": 2, "bounced": 2}
    rows: list[ShareRow] = []
    pending: list[tuple[uuid.UUID, str]] = []
    for r in sorted(recipients, key=lambda r: order.get(r.status, 9)):
        sent = got.get(r.id)
        state = _row_state(r, sent, via)
        if state is None:
            continue
        if r.status == "active" and issues_today:
            if sent and sent[0] == "sent":
                word = "Sent" if str(r.id) in via else "Got"
                state = f"{word} today’s · {fmt.clock(sent[1])}"
            elif sent is None:
                state = "Not sent today’s yet"
                pending.append((r.id, r.name or r.email))
        role = role_shown(r.role)
        how = r.email + (f" · {role}" if role else "") + (f" · {state}" if state else "")
        rows.append(
            ShareRow(r.id, r.name, r.email, role, r.status, how, str(r.id) in (new or set()))
        )
    count = sum(1 for r in rows if r.status == "active")
    sending = _sending(s, ids)
    foot = _foot(company, bool(issues_today), sending, [n for _, n in pending], count)
    can = bool(company.email_delivery and issues_today and pending and not sending)
    return ShareView(
        brief=brief,
        subtitle=share.sent_line(body),
        rows=rows,
        count=count,
        suggestion=_suggestion(
            s, settings, brief, dict(issues_today[0].body) if issues_today else {}, today
        ),
        delivery=delivery,
        on_options=schedule_on_options(sched),
        issue_id=ids[0] if ids else None,
        foot=foot,
        can_send=can,
        sending=sending,
        pending=[i for i, _ in pending] if can else [],
        body=body,
    )


def _sent_toast(s: Session, job_id: uuid.UUID | None) -> dict[str, Any] | None:
    """After Send now or Send today's only: who got it, or the address that bounced. None while
    the job is still sending (the footer says so and the panel polls)."""
    from othor.briefs.models import Recipient
    from othor.mail.models import Delivery

    job = s.scalars(sa.select(Job).where(Job.id == job_id)).first() if job_id else None
    if job is None or not str(job.dedupe_key or "").startswith(SHARE_JOB):
        return None
    if job.status in ("queued", "running"):
        return {"poll": True}
    ids = [uuid.UUID(str(x)) for x in job.payload.get("only") or []]
    rows = s.execute(
        sa.select(Recipient.name, Recipient.email, Delivery.status)
        .join(Delivery, Delivery.recipient_id == Recipient.id)
        .where(
            Delivery.brief_issue_id == uuid.UUID(str(job.payload.get("issue_id"))),
            Delivery.recipient_id.in_(ids),
            Delivery.kind == "brief",
        )
    ).all()
    bounced = [e for _n, e, st in rows if st == "bounced"]
    if bounced:
        return {"text": f"Didn’t send to {bounced[0]} · the address bounced", "kind": "err"}
    sent = [n or e for n, e, st in rows if st == "sent"]
    if not sent:
        return {"text": "Didn’t send today’s brief · it will try again", "kind": "err"}
    who = sent[0] if len(sent) == 1 else f"{N.count(len(sent))} people"
    return {"text": f"Sent today’s brief to {who}"}


def share_toast(
    s: Session, sv: ShareView, args: dict[str, str], now_local: dt.datetime
) -> dict[str, Any] | None:
    """The panel's toast from the address it came back to: `added`, `removed` (with Undo),
    `changed` (with Undo) or `sent`. {text, kind, undo: {action, fields}, poll}."""
    from othor.briefs import share
    from othor.briefs.models import BriefVersion, Recipient

    def rid(key: str) -> Any:
        try:
            k = uuid.UUID(args.get(key) or "")
        except ValueError:
            return None
        return s.scalars(
            sa.select(Recipient).where(Recipient.id == k, Recipient.brief_id == sv.brief.id)
        ).first()

    base = f"/brief/{sv.brief.id}"
    if args.get("added"):
        r = rid("added")
        if r is not None:
            when = share.first_send(sv.body, now_local)
            clock = fmt.clock(sv.delivery["time"])
            return {"text": f"Added {r.name or r.email} · gets the brief from {when} {clock}"}
    if args.get("removed"):
        r = rid("removed")
        if r is not None and r.status == "removed":
            return {
                "text": f"Removed {r.name or r.email} · their links stopped",
                "undo": {
                    "action": f"{base}/recipients",
                    "fields": {"r_email": r.email, "r_name": r.name, "undo": "1", "via": "share"},
                },
            }
    if args.get("changed") in share.DELIVERY_FIELDS:
        prev = s.scalars(
            sa.select(BriefVersion).where(
                BriefVersion.brief_id == sv.brief.id,
                BriefVersion.number == sv.brief.current_version - 1,
            )
        ).first()
        when = share.first_send(sv.body, now_local)
        out: dict[str, Any] = {
            "text": f"{share.change_line(str(args['changed']), sv.body)} · from {when}"
        }
        if prev is not None:
            from othor.briefs.schedule import clean_on, kind

            pb = dict(prev.body)
            fields = {
                "schedule": kind(pb),
                "time": str(pb.get("time") or "06:00"),
                "email_format": "full" if pb.get("email_format") == "full" else "simple",
                "undo": "1",
            }
            on = clean_on(kind(pb), pb.get("on"))
            if on is not None:
                fields["on"] = on
            out["undo"] = {"action": f"{base}/share/delivery", "fields": fields}
        return out
    if args.get("sent"):
        try:
            jid = uuid.UUID(args["sent"])
        except ValueError:
            return None
        return _sent_toast(s, jid)
    return None
