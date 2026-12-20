# SPDX-License-Identifier: Apache-2.0
"""What to do (Morning Brief 2.5, #110; docs/plans/what-to-do.md § C, D): the rows a brief's
"What to do" section, Home's "What to do today" card and the What to do page draw. Every value
is the stored issue's (`actions`, built by `othor.briefs.actions` at the run); this only adds
what changes after the run: the owner's holds (Snoozed until 8 Nov, Muted), a watch already
following the number, and where each link goes."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import sqlalchemy as sa
from markupsafe import Markup, escape
from sqlalchemy.orm import Session

from othor.briefs import words
from othor.briefs.models import Brief, BriefIssue
from othor.core import fmt, lead_icons
from othor.core.numbers import N
from othor.core.tenancy import Repo
from othor.engine.models import Run

START = 3  # "Start here": the first three across the briefs
HOME = 5  # Home's card: the first five

# a figure in an action's sentence, as code wrote it (rule 1): money, a share, a count with its
# unit, a day of the month. Bold on the page (0.33.1, the owner's approved design)
_FIGURE = re.compile(
    r"(?:[₹$€£]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:Cr|L|M|K|B))?"
    r"|(?<![A-Za-z0-9])\d{1,2}\s(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b"
    r"|(?<![A-Za-z0-9.,])\d[\d,]*(?:\.\d+)?(?:%|\+)?(?:\s(?:days?|d|customers|weeks?|months?)\b)?)"
)


def bold_figures(text: str) -> Markup:
    """The sentence with its figures in bold, escaped first (a sentence never carries markup)."""
    out, last = [], 0
    for m in _FIGURE.finditer(text):
        out.append(escape(text[last : m.start()]))
        out.append(Markup("<b>{}</b>").format(m.group(0)))
        last = m.end()
    out.append(escape(text[last:]))
    return Markup("").join(out)


def watch_href(back: str, fp: str, run: int) -> str | None:
    """Watch this on the page it's pressed on (0.33.1): the page's own address with
    ?panel=watch, so the panel opens in place and Close and Start watching stay there."""
    from urllib.parse import urlencode

    from othor.web.routes.sweep import back_to

    to = back_to(back)
    if to is None:
        return None
    return to + "?" + urlencode({"panel": "watch", "fp": fp, "run": run})


def action_plan_href(brief_id: Any) -> str:
    """A brief's own Action plan, on its signed-in page (#110, owner 25 Nov 2026)."""
    return f"/brief/{brief_id}#action-plan"


def goal_panel_href(base: str | None, metric: Any, goal: Any) -> str | None:
    """A goal row's link: its number's forecast panel on the brief page `base`, as the goal
    (0.53.1, owner 7 Dec 2026: it opens over the Action plan in place, as a finding does)."""
    if not base or not metric or not goal:
        return None
    return f"{base}?{urlencode({'panel': 'forecast', 'metric': str(metric), 'goal': str(goal)})}"


def _held(s: Session, today: dt.date) -> dict[str, str]:
    from othor.web.brief_view import held

    return held(s, today)


def _units(s: Session, run: Run | None) -> dict[str, str]:
    if run is None:
        return {}
    from othor.ontology import specs

    sp = specs.by_id(s, run.spec_id)  # read once per page (Home speed, 8 Dec 2026)
    body = (sp.compiled if sp is not None else None) or {}
    return {k: str(m.get("unit") or "") for k, m in (body.get("metrics") or {}).items()}


def _watching(s: Session, a: dict[str, Any], units: dict[str, str]) -> str | None:
    from othor.engine import watches

    if a.get("kind") != "finding" or not a.get("fingerprints"):
        return None
    w = watches.covering(
        s,
        {
            "fingerprint": a["fingerprints"][0],
            "metric": a.get("metric"),
            "detector": a.get("detector"),
            "entities": (a.get("watch") or {}).get("entities") or [],
            "breakdown_value": (a.get("watch") or {}).get("breakdown_value"),
        },
    )
    if w is None:
        return None
    unit = units.get(str((w.indicator or {}).get("metric") or a.get("metric") or ""))
    return "Watching · " + watches.label(w, unit or None)


def card_watch(s: Session, run: Run | None, fps: list[str], back: str) -> dict[str, dict[str, Any]]:
    """Watch on a brief's item cards (0.33.1, the owner's decision of 22 Nov): per fingerprint,
    the label of a watch already following its number ("Watching · alert above 8 · …"), else the
    in-place Watch link where a watch can be drafted (`watches.can_draft`), from the run's stored
    findings. Nothing for a read-only page (no run)."""
    if run is None or not fps:
        return {}
    from othor.engine import watches
    from othor.engine.models import Finding

    rows = s.scalars(
        sa.select(Finding).where(Finding.run_id == run.id, Finding.fingerprint.in_(fps))
    ).all()
    units = _units(s, run)
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        f = {**(r.body or {}), "fingerprint": r.fingerprint}
        w = watches.covering(s, f)
        if w is not None:
            unit = units.get(str((w.indicator or {}).get("metric") or f.get("metric") or ""))
            out[r.fingerprint] = {"watching": "Watching · " + watches.label(w, unit or None)}
        elif watches.can_draft(f):
            out[r.fingerprint] = {"href": watch_href(back, r.fingerprint, run.number)}
    return out


def _tone(a: dict[str, Any]) -> str:
    st = str(a.get("status") or "")
    if a.get("kind") == "goal" or st.endswith("the limit"):
        return "off"
    return "new" if st.lower().startswith("new") else "open"


_NEW_ON_GOAL = re.compile(r"likely range [^)·]+|\d+(?:\.\d+)?% likely")


def _labelled(why: list[dict[str, Any]]) -> None:
    """Home review #3 (owner, 7 Dec 2026): a row's link says only what the sentence above it
    doesn't. A goal's keeps what is new (its likely range, its chance); a finding's reads "See the
    finding" (numbered when there are two), its title in the tooltip."""
    found = [w for w in why if not w["goal"] and w["href"] != "/sweep?tab=watching"]
    for i, w in enumerate(found, start=1):
        w["label"] = "See the finding" if len(found) == 1 else f"See finding {i}"
    for w in why:
        if w["goal"]:
            new = _NEW_ON_GOAL.findall(w["title"])
            if new:
                w["label"] = " · ".join(x.strip() for x in new)
                w["label"] = w["label"][:1].upper() + w["label"][1:]


def rows(
    s: Session,
    shown: list[dict[str, Any]],
    *,
    today: dt.date,
    run: int | None,
    back: str,
    finding_href: str,
    units: dict[str, str] | None = None,
    goal_base: str | None = None,
) -> list[dict[str, Any]]:
    """One row per action, numbered. `finding_href`: the link to a finding, with "{fp}" in it;
    `back`: where a hold or a watch returns (sweep.back_to's keys); `run`: the run number the
    hold routes look the finding up in (None: no buttons, a read-only page); `goal_base`: the
    brief page whose goal panel a goal row opens over the page, in place (0.53.1, owner 7 Dec
    2026; None: a goal row has no link, as on a read-only page)."""
    held = _held(s, today) if run is not None else {}
    units = units or {}
    out = []
    for n, a in enumerate(shown, start=1):
        fps = list(a.get("fingerprints") or [])
        ids = a.get("brief_ids") or {}
        why = []
        for w in a.get("why") or []:
            if w.get("fingerprint"):
                href = finding_href.replace("{fp}", str(w["fingerprint"]))
            elif w.get("goal"):
                # the goal's own panel over this page, as a finding's (0.53.1, owner 7 Dec 2026)
                href = goal_panel_href(goal_base, a.get("metric"), w["goal"])
            else:
                href = "/sweep?tab=watching"
            why.append(
                {
                    "title": str(w.get("title") or ""),
                    "href": href,
                    "goal": bool(w.get("goal")),
                    "over": bool(w.get("goal")) and href is not None,
                }
            )
        _labelled(why)
        who = a.get("who") or None
        said = str(a.get("said") or a.get("text") or "")
        # the sentence already names who to ask: the row doesn't say it twice (0.33.1)
        if who and who.get("name") and str(who["name"]) in said:
            who = None
        watching = _watching(s, a, units) if run is not None else None
        can_watch = (
            run is not None
            and a.get("kind") == "finding"
            and bool((a.get("watch") or {}).get("can"))
            and watching is None
            and bool(fps)
        )
        out.append(
            {
                "n": n,
                "key": a.get("key"),
                "said": said,
                "said_html": bold_figures(said),
                "status": str(a.get("status") or ""),
                "tone": _tone(a),
                "why": why,
                "who": ", ".join(x for x in (who.get("name"), who.get("role")) if x) if who else "",
                "by": a.get("by") or "",
                "money": a.get("money") or "",
                "money_note": a.get("money_note") or "",
                "briefs": list(a.get("briefs") or []),
                # #110 (owner, 25 Nov 2026): each brief it is in, a link to that brief's own
                # Action plan (Home's card and the Action plan page; a brief's own rows have none)
                "brief_links": [
                    {"name": b, "href": action_plan_href(ids[b])}
                    for b in a.get("briefs") or []
                    if b in ids
                ],
                "fp": fps[0] if fps else None,
                "also": ",".join(fps[1:]),
                "holdable": run is not None and a.get("kind") != "goal" and bool(fps),
                "held": next((held[fp] for fp in fps if fp in held), None),
                "watching": watching,
                # Watch this in place on this page (0.33.1): the page shows the panel itself
                "watch_href": (
                    watch_href(back, fps[0], run) if can_watch and run is not None else None
                ),
                "run": run,
                "back": back,
                # style C (owner, 26 Nov 2026): a step from an outside number carries its kind's
                # icon, looked up from the stored action (its detector, its finding's title)
                "icon": lead_icons.for_finding(
                    {"detector": a.get("detector"), "text": {"title": why[0]["title"]}}
                )
                if a.get("kind") == "finding" and why
                else None,
            }
        )
    return out


def _names(s: Session, issue: BriefIssue) -> dict[str, str]:
    from othor.briefs.shown_issue import source_names

    return source_names(s, issue.company_id)


def named_actions(
    body: dict[str, Any], issue: BriefIssue, names: dict[str, str]
) -> list[dict[str, Any]]:
    """An issue's actions as shown (`words.actions`), each sentence naming its sources as Data
    sources names them (#217): the stored template's and Othor AI's alike."""
    return named_actions_of(body.get("actions") or [], issue.prose, names)


def named_actions_of(
    actions: list[Any], prose: dict[str, Any] | None, names: dict[str, str]
) -> list[dict[str, Any]]:
    """`named_actions` from an issue's stored actions and prose alone."""
    from othor.connectors import naming

    out = words.actions({"actions": actions}, naming.prose(prose, names))
    if not names:
        return out
    return [
        {
            **a,
            **({"text": naming.shown(str(a["text"]), names)} if a.get("text") else {}),
            "said": naming.shown(str(a["said"]), names),
        }
        for a in out
    ]


def for_issue(
    s: Session,
    issue: BriefIssue | None,
    run: Run | None,
    today: dt.date,
    *,
    base: str,
    q: str,
    back: str,
    readonly: bool = False,
    body: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """A brief's own "What to do" section: its issue's actions (at most three); `body`: the
    issue as the page shows it (`shown_issue.load`, fixes 0.42.1), else as stored."""
    if issue is None:
        return []
    shown = named_actions(issue.body if body is None else body, issue, _names(s, issue))
    if not shown:
        return []
    return rows(
        s,
        shown,
        today=today,
        run=None if readonly or run is None else run.number,
        back=back,
        finding_href=f"{base}/finding/{{fp}}?{q}",
        units=_units(s, run),
        goal_base=None if readonly else base,
    )


class _Body:
    """A stored issue with its body as shown today; everything else is the issue's own."""

    def __init__(self, issue: Any, body: dict[str, Any]) -> None:
        self._issue, self.body = issue, body

    def __getattr__(self, name: str) -> Any:
        return getattr(self._issue, name)


@dataclass
class Page:
    """The What to do page (and Home's card): today's actions across the briefs."""

    date: dt.date | None = None
    time: str = ""
    briefs: list[tuple[str, int]] = field(default_factory=list)  # (name, count) for the tabs
    # #110 (owner, 25 Nov 2026): each brief's name to its own Action plan
    links: dict[str, str] = field(default_factory=dict)
    start: list[dict[str, Any]] = field(default_factory=list)
    also: list[dict[str, Any]] = field(default_factory=list)
    nothing: list[str] = field(default_factory=list)
    held: dict[str, int] = field(default_factory=dict)  # {"snoozed": n, "muted": n}
    # Recently resolved (owner, 22 Nov 2026): the last 30 days' actions whose reason is gone
    resolved: list[dict[str, Any]] = field(default_factory=list)
    resolved_week: int = 0

    @property
    def all(self) -> list[dict[str, Any]]:
        return self.start + self.also

    @property
    def held_line(self) -> str:
        n, m = self.held.get("snoozed", 0), self.held.get("muted", 0)
        if n and m:
            return f"{N.count(n + m)} snoozed or muted"
        if n:
            return f"{N.count(n)} snoozed"
        return f"{N.count(m)} muted" if m else ""


SHOWN = ("ready", "rerun")  # a brief issue a reader sees (failed ones are not)


def _latest(s: Session) -> list[tuple[Brief, BriefIssue]]:
    """Each active brief's newest issue on the newest day any brief has one: the 06:00 issue or a
    later Run again now's, as Home and the brief cards show (22 Nov 2026: the page read the 06:00
    issue and said "Nothing needs you today" beside a rerun's three actions)."""
    from othor.briefs import service

    briefs = service.in_view(  # a member's own briefs only (0.49)
        s,
        list(
            s.scalars(
                sa.select(Brief)
                .where(Brief.deleted_at.is_(None), Brief.status == "active")
                .order_by(Brief.is_default.desc(), Brief.position, Brief.created_at)
            )
        ),
    )
    day = s.scalar(
        sa.select(sa.func.max(BriefIssue.date)).where(
            BriefIssue.status.in_(SHOWN), BriefIssue.brief_id.in_([b.id for b in briefs] or [None])
        )
    )
    if day is None:
        return []
    # every brief's newest issue that day in one query (Home review #10, owner 7 Dec 2026)
    newest: dict[Any, BriefIssue] = {}
    for i in s.scalars(
        sa.select(BriefIssue)
        .where(
            BriefIssue.brief_id.in_([b.id for b in briefs]),
            BriefIssue.date == day,
            BriefIssue.status.in_(SHOWN),
        )
        .order_by(BriefIssue.created_at.desc())
    ):
        newest.setdefault(i.brief_id, i)
    return [(b, newest[b.id]) for b in briefs if b.id in newest]


def page(s: Session, today: dt.date, back: str = "action-plan") -> Page:
    """Today's actions across the briefs; `back`: where the buttons return ("home" on Home)."""
    from othor.engine import holds

    got = _latest(s)
    p = Page()
    snoozes, mutes = holds.active(s, today)
    p.held = {"snoozed": len(snoozes), "muted": len(mutes)}
    if not got:
        return p
    p.date = got[0][1].date
    p.time = str(got[0][1].body.get("time") or "")
    merged: dict[str, dict[str, Any]] = {}
    runs: dict[str, Run | None] = {}
    counts: dict[str, int] = {}
    nothing: list[str] = []
    from othor.briefs import shown_issue
    from othor.core import memo, plugins

    settings = plugins.settings()
    for b, stored in got:
        # 0.48: each issue as its page shows it (today's words for one made by older rules)
        issue = _Body(stored, shown_issue.load(s, settings, stored)) if settings else stored
        for g in issue.body.get("goals") or []:
            if g.get("tone") == "ok":
                line = f"On track: {g['text']}."
                if line not in nothing:
                    nothing.append(line)
        note = issue.body.get("ahead_note")
        if note and note not in nothing:
            nothing.append(str(note))
        for a in named_actions(issue.body, issue, _names(s, issue)):
            key = a["key"] if a.get("kind") != "finding" else "|".join(sorted(a["fingerprints"]))
            if key not in merged:
                merged[key] = {**a, "briefs": [], "brief_ids": {}}
                runs[key] = memo.get(
                    s, ("todo_run", issue.run_id), lambda i=issue: Repo(s).get(Run, i.run_id)
                )
            if b.name not in merged[key]["briefs"]:
                merged[key]["briefs"].append(b.name)
                merged[key]["brief_ids"][b.name] = b.id
                counts[b.name] = counts.get(b.name, 0) + 1
    p.briefs = [(b.name, counts[b.name]) for b, _ in got if counts.get(b.name)]
    p.links = {b.name: action_plan_href(b.id) for b, _ in got if counts.get(b.name)}
    p.nothing = nothing
    units = _units(s, next(iter(runs.values()), None))
    all_rows = []
    for key, a in merged.items():
        run = runs[key]
        (r,) = rows(
            s,
            [a],
            today=today,
            run=run.number if run is not None else None,
            back=back,
            finding_href=f"/sweep/finding/{{fp}}?run={run.number if run else ''}",
            units=units,
            goal_base=next((f"/brief/{i}" for i in (a.get("brief_ids") or {}).values()), None),
        )
        all_rows.append(r)
    for i, r in enumerate(all_rows, start=1):
        r["n"] = i
    p.start, p.also = all_rows[:START], all_rows[START:]
    p.resolved = kept_history(s, today, got)
    week = today - dt.timedelta(days=6)
    p.resolved_week = sum(1 for r in p.resolved if r["on_date"] >= week)
    return p


HISTORY_DAYS = 90  # how far back an action's first day is looked for


def _seen(
    s: Session, today: dt.date, names: dict[Any, str]
) -> tuple[dict[str, dict[str, Any]], list[dt.date]]:
    """Every action the stored issues of the last HISTORY_DAYS carried, by key: the last one
    shown, its first and last day, the findings it held, the briefs it was in.

    Home speed (8 Dec 2026): a company with a long history has hundreds of issues here, each
    body 20–30 KB, and the page read them all whole (half a second on othor.ai). Only each
    issue's actions and prose are read, and only for the newest issue of a brief's day."""
    from othor.briefs.shown_issue import source_names

    if not names:
        return {}, []
    cols = (BriefIssue.id, BriefIssue.brief_id, BriefIssue.date)
    newest: dict[tuple[Any, dt.date], Any] = {}
    for iid, bid, day in s.execute(
        sa.select(*cols)
        .where(
            BriefIssue.brief_id.in_(list(names)),
            BriefIssue.status.in_(SHOWN),
            BriefIssue.date >= today - dt.timedelta(days=HISTORY_DAYS),
        )
        .order_by(BriefIssue.date, BriefIssue.created_at)
    ).all():  # a rerun's issue replaces the 06:00 one of its day
        newest[(bid, day)] = iid
    if not newest:
        return {}, []
    stored: dict[Any, tuple[list[Any], Any, Any]] = {}
    ids = list(newest.values())
    for k in range(0, len(ids), 500):  # the IN list kept short on any database
        for iid, actions, prose, cid in s.execute(
            sa.select(
                BriefIssue.id, BriefIssue.body["actions"], BriefIssue.prose, BriefIssue.company_id
            ).where(BriefIssue.id.in_(ids[k : k + 500]))
        ).all():
            stored[iid] = (actions or [], prose, cid)
    seen: dict[str, dict[str, Any]] = {}
    known = source_names(s, next(iter(stored.values()))[2]) if stored else {}
    for (bid, day), iid in sorted(newest.items(), key=lambda kv: (kv[0][1], str(kv[0][0]))):
        actions, prose, _cid = stored[iid]
        for a in named_actions_of(actions, prose, known):
            key = str(a.get("key") or "")
            if not key:
                continue
            e = seen.setdefault(key, {"a": a, "first": day, "last": day, "fps": [], "briefs": []})
            e["a"], e["last"] = a, max(e["last"], day)
            for fp in a.get("fingerprints") or []:
                if fp not in e["fps"]:
                    e["fps"].append(fp)
            if names[bid] not in e["briefs"]:
                e["briefs"].append(names[bid])
    return seen, sorted({d for _, d in newest})


def _findings_now(s: Session, fps: list[str]) -> dict[str, Any]:
    """Each finding's last stored row (`resolved.FindingNow`): open, resolved, covered or merged,
    with the day and Sweep's reason."""
    from othor.briefs.resolved import FindingNow
    from othor.engine.models import Finding

    out: dict[str, Any] = {}
    if not fps:
        return out
    # Home speed (8 Dec 2026): only each finding's last stored row is read (it was every row of
    # every run, 7,600 on a company with a year of nights)
    last = (
        sa.select(Finding.fingerprint.label("fp"), sa.func.max(Run.number).label("n"))
        .join(Run, Run.id == Finding.run_id)
        .where(Finding.fingerprint.in_(fps))
        .group_by(Finding.fingerprint)
        .subquery()
    )
    got = s.execute(
        sa.select(Finding, Run.number, Run.run_date)
        .join(Run, Run.id == Finding.run_id)
        .join(last, sa.and_(last.c.fp == Finding.fingerprint, last.c.n == Run.number))
        .order_by(Run.number)
    ).all()
    for f, number, run_date in got:  # the last stored row wins
        body = f.body or {}
        status = str(body.get("status") or f.status)
        res = body.get("resolved") or {}
        on = dt.date.fromisoformat(res["date"]) if res.get("date") else run_date
        out[f.fingerprint] = FindingNow(
            status, None if status == "open" else on, str(res.get("reason") or ""), number
        )
    return out


def _holds_now(s: Session, today: dt.date) -> dict[str, Any]:
    from othor.briefs.resolved import Hold
    from othor.engine import holds
    from othor.engine.models import Mute, Snooze

    out: dict[str, Any] = {}
    for sn in s.scalars(
        sa.select(Snooze).where(
            Snooze.ended_at.is_(None), Snooze.until >= today, holds.seen(Snooze)
        )
    ):
        out[sn.fingerprint] = Hold("snoozed", sn.created_at.date(), sn.until)
    for mu in s.scalars(sa.select(Mute).where(Mute.ended_at.is_(None), holds.seen(Mute))):
        out[mu.fingerprint] = Hold("muted", mu.created_at.date(), None)
    return out


def _watches_now(s: Session, keys: list[str]) -> dict[str, tuple[str, dt.date | None]]:
    import uuid

    from othor.engine.models import Watch

    ids = []
    for k in keys:
        try:
            ids.append(uuid.UUID(k.removeprefix("watch:")))
        except ValueError:
            continue
    if not ids:
        return {}
    return {
        str(w.id): (w.status, w.stopped_at.date() if w.stopped_at else None)
        for w in s.scalars(sa.select(Watch).where(Watch.id.in_(ids)))
    }


def changed_at(s: Session, company_id: Any) -> tuple[Any, int]:
    """The company's last recorded change: its newest event's time and how many events carry
    that time. Every owner action and system event writes one (snoozes, mutes, watches, a brief's
    words, a rerun), so a result keyed by it is made again after any change (0.61, speed)."""
    from othor.core.models import Event

    last = sa.select(sa.func.max(Event.at)).where(Event.company_id == company_id)
    n, at = s.execute(
        sa.select(sa.func.count(), sa.func.max(Event.at)).where(
            Event.company_id == company_id, Event.at >= last.scalar_subquery()
        )
    ).one()
    return (at, int(n or 0))


def kept_history(
    s: Session, today: dt.date, got: list[tuple[Brief, BriefIssue]]
) -> list[dict[str, Any]]:
    """`history`, kept in this process until anything it reads changes (0.61, speed: 150–170 ms
    of every Home on othor.ai): keyed by the company and its database, today, the briefs'
    names and today's issues, the company's last recorded change and the formatter's render."""
    if not got:
        return []
    from othor.web import run_cache

    cid = got[0][1].company_id
    key = (
        "todo_history",
        str(cid),
        str(s.get_bind().url),  # this install's database (a test's own copy too)
        today,
        tuple((str(b.id), b.name, str(i.id)) for b, i in got),
        changed_at(s, cid),
        fmt.render_key(),
    )
    return list(run_cache.remember(key, lambda: history(s, today, got)))


def history(
    s: Session, today: dt.date, got: list[tuple[Brief, BriefIssue]]
) -> list[dict[str, Any]]:
    """Recently resolved (owner, 22 Nov 2026): every action the stored issues carried, against
    today's issues and the state of its reason now (`othor.briefs.resolved`, rule 1: decided by
    code). Read from stored rows only: issues, findings, holds, today's goals, watches."""
    from othor.briefs import resolved as rs

    if not got:
        return []
    seen, days = _seen(s, today, {b.id: b.name for b, _ in got})
    today_keys: set[str] = set()
    today_fps: set[str] = set()
    goals: dict[str, tuple[str, bool]] = {}
    for _b, i in got:
        for a in i.body.get("actions") or []:
            today_keys.add(str(a.get("key") or ""))
            today_fps.update(a.get("fingerprints") or [])
        for g in i.body.get("goals") or []:
            goals[str(g.get("key"))] = (str(g.get("tone") or ""), bool(g.get("on_track")))
    items = [
        rs.Seen(
            key=k,
            kind=str(e["a"].get("kind") or ""),
            fingerprints=tuple(e["fps"]),
            said=str(e["a"].get("said") or e["a"].get("text") or ""),
            first=e["first"],
            last=e["last"],
            briefs=tuple(e["briefs"]),
            goal=next((w["goal"] for w in e["a"].get("why") or [] if w.get("goal")), None),
            watch=k.removeprefix("watch:") if k.startswith("watch:") else None,
        )
        for k, e in seen.items()
    ]
    got_resolved = rs.resolve(
        items,
        today_keys=today_keys,
        today_fps=today_fps,
        findings=_findings_now(s, sorted({fp for e in seen.values() for fp in e["fps"]})),
        holds=_holds_now(s, today),
        goals=goals,
        watches=_watches_now(s, [k for k in seen if k.startswith("watch:")]),
        days=days,
        today=today,
    )
    out = []
    for r in got_resolved:
        if r.fingerprint:
            href = f"/sweep/finding/{r.fingerprint}" + (f"?run={r.run}" if r.run else "")
        elif r.goal:
            href = "/ontology#goals"
        else:
            href = "/sweep?tab=watching"
        out.append(
            {
                "key": r.key,
                "said": r.said,
                "said_html": bold_figures(r.said),
                "reason": r.reason,
                "icon": r.icon,
                "open_for": rs.open_for(r),
                "on": fmt.day_month(r.on),
                "on_date": r.on,
                "href": href,
                "briefs": list(r.briefs),
            }
        )
    return out
