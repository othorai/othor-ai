# SPDX-License-Identifier: Apache-2.0
"""The weather banner on Home (v0.12 part 1a): the scene, the line and the why, read from the run's
stored `weather.json` (computed at its brief step, never here), and the scene's icon inline."""

from __future__ import annotations

import datetime as dt
import functools
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from markupsafe import Markup

from othor.briefs import outlook as ol
from othor.briefs import weather
from othor.core import fmt
from othor.core.config import Settings
from othor.core.numbers import N
from othor.engine.store import RunFiles
from othor.engine.sweep_text import money

ICONS = Path(__file__).resolve().parent / "static" / "weather" / "icons"
_ID = re.compile(r'\bid="([^"]+)"')

SHOW_PICKED = False  # the banner's "How this was picked" link (owner, 12 Nov 2026: hide for now)


@functools.cache
def _svg(file: str) -> str:
    return (ICONS / f"{file}.svg").read_text().strip()


def icon(file: str, suffix: str) -> Markup:
    """The scene's 48 px icon (currentColor), its ids made unique on the page (No signal's mask):
    several icons on one page never share an id, given a different `suffix` each."""
    svg = _svg(file)
    tag = suffix
    for i in sorted(set(_ID.findall(svg))):
        svg = svg.replace(f'id="{i}"', f'id="{i}-{tag}"').replace(f"#{i})", f"#{i}-{tag})")
    svg = svg.replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)
    return Markup(svg)  # noqa: S704 — the owner's own static file, no data in it


def banner(settings: Settings, run: Any) -> dict[str, Any] | None:
    """What the banner shows for a sealed run; None before the first run or for a run sealed
    before v0.12 (no stored weather)."""
    got = _stored(settings, run)
    if got is None:
        return None
    # "How this was picked" is hidden on the banner for now (owner, 12 Nov 2026); the panel
    # stays at its address
    return _banner(got[1], run, "home", "/home?panel=weather" if SHOW_PICKED else "")


# Home review #12 (owner, 7 Dec 2026): a page says what a stored label means in plain words; the
# stored label (and the email made from it) keeps its words
SHOWN_LABEL = {"Limited view": "Hard to call"}


def shown_label(label: str) -> str:
    return SHOWN_LABEL.get(label, label)


def _banner(doc: dict[str, Any], run: Any, suffix: str, picked: str) -> dict[str, Any]:
    s = weather.SCENES[doc["scene"]]
    return {
        "key": s.key,
        "file": s.file,
        "name": shown_label(s.label),
        "line": ol.plain_line(doc["line"]),
        "icon": icon(s.file, suffix),
        "why": f"From run #{run.number:04d} · "
        + ", ".join(ol.plain_line(x) for x in doc.get("why") or []),
        "picked": picked,
    }


# --- the outlook (part 1b) ---------------------------------------------------------------------

HOME = "/home"


def _stored(
    settings: Settings, run: Any, brief: Any = None
) -> tuple[RunFiles, dict[str, Any]] | None:
    """The company's stored weather (Home), or with `brief` that brief's own (part 1c), with its
    scope as `brief_scope`."""
    if run is None:
        return None
    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    if brief is not None:
        got = weather.stored_brief(files, brief)
        return None if got is None else (files, {**got["weather"], "brief_scope": got["scope"]})
    doc = weather.stored(files)
    return None if doc is None or doc.get("scene") not in weather.SCENES else (files, doc)


def outlook(settings: Settings, run: Any, today: dt.date | None = None) -> dict[str, Any] | None:
    """The four week cards and the Ahead line, as stored with the run's weather (computed at its
    brief step, never here). None for a run sealed before part 1b. `today`: the day the page is
    opened, which names the weeks (0.47.2: never "This week" for a week already gone)."""
    got = _stored(settings, run)
    return _outlook(
        got[1] if got else None,
        f"{HOME}?",
        "wk",
        run_date=run.run_date if run is not None else None,
        today=today,
    )


def _name(w: dict[str, Any], run_date: dt.date | None, today: dt.date | None) -> str:
    """A stored week's name as shown on the day the page is opened (`outlook.shown_name`)."""

    if run_date is None or today is None or not w.get("start") or not w.get("end"):
        return str(w["name"])
    return ol.shown_name(
        int(w["week"]),
        dt.date.fromisoformat(w["start"]),
        dt.date.fromisoformat(w["end"]),
        run_date,
        today,
    )


def _named(name: str, dates: str) -> dict[str, str]:
    """A week card's name and dates, each said once (Home review #12, owner 7 Dec 2026): a week
    named by its first day ("Week of 2 Nov") is named by its dates ("2–8 Nov") alone; "This week"
    and "Next week" keep their dates under them."""
    if name.startswith("Week of "):
        return {"name": dates, "dates": ""}
    return {"name": name, "dates": dates}


def _outlook(
    doc: dict[str, Any] | None,
    here: str | None,
    suffix: str,
    run_date: dt.date | None = None,
    today: dt.date | None = None,
) -> dict[str, Any] | None:
    """`here`: the page's address with its query, ending in "?" or "&", that the panel links
    add to; None on a read-only page (the recipients' view: no panel links)."""
    o = (doc or {}).get("outlook")
    if not o or not o.get("weeks"):
        return None
    weeks = [
        {
            "week": w["week"],
            "key": w["scene"],
            **_named(_name(w, run_date, today), str(w["dates"])),
            "label": shown_label(str(w["label"])),
            "line": ol.plain_line(w["line"]),
            "icon": icon(w["file"], f"{suffix}{w['week']}"),
            "worst": o.get("worst") == w["week"],
            "href": f"{here}panel=forecast&week={w['week']}" if here is not None else None,
        }
        for w in o["weeks"]
    ]
    link = o.get("ahead") and here is not None
    return {
        "title": f"Ahead · next {N.count(len(weeks))} weeks",
        "hint": "from forecasts, goals and deadlines",
        "weeks": weeks,
        "ahead": ol.plain_line(o.get("ahead_line")),
        "href": f"{here}panel=forecast&week=ahead" if link else None,
    }


# --- each brief's own (part 1c) ----------------------------------------------------------------


def brief_weather(
    settings: Settings, run: Any, brief: Any, here: str | None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """A brief's banner and outlook, from its run's stored per-brief weather (computed at the
    brief step, never here). `here`: the brief page's address the panel links add to; None for
    the read-only recipients' view. (None, None) for a run sealed before part 1c."""
    got = _stored(settings, run, brief)
    if got is None:
        return None, None
    return _banner(got[1], run, "brief", ""), _outlook(got[1], here, "bwk")


def _item(o: dict[str, Any], week: str | None) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The week asked for and the item its panel shows: the week's top item, or for "ahead" the
    Ahead line's item."""
    weeks = {str(w["week"]): w for w in o["weeks"]}
    if week == "ahead" and o.get("ahead"):
        w = weeks[str(o["ahead"]["week"])]
        ref = o["ahead"]["item"]
    else:
        w = weeks.get(week or "") or o["weeks"][0]
        ref = w.get("top")
    item = next((x for x in w["items"] if f"{x['kind']}:{x['key']}" == ref), None)
    return w, item


def _params(row: dict[str, Any], unit: str | None) -> str:
    from othor.briefs import values

    p = row.get("params") or {}
    parts = []
    if p.get("sigma") is not None:
        parts.append(f"one-week error σ {values.text(unit, p['sigma'])}")
    if row.get("aicc") is not None:
        parts.append(f"AICc {N.number(Decimal(str(row['aicc']))):.1}")
    parts.append("seasonal" if p.get("seasonal") else "no seasonality")
    return ", ".join(parts)


FORECASTS = "/forecasts?window=4w"  # the Forecasts page on its next four weeks (EE)


def forecasts_on() -> bool:
    """The Forecasts page is installed and licensed (its menu item is there): only then do Home's
    weeks and a brief's What's ahead link to it (#109, owner 25 Nov 2026); without it nothing
    changes."""
    from othor.core import plugins

    return any(n.key == "forecasts" for n in plugins.nav_all())


def week_on_forecasts(week: Any) -> str | None:
    """A week of the outlook on Forecasts, landed on and outlined (#109): week 1-4, else None."""
    try:
        n = int(week)
    except (TypeError, ValueError):
        return None
    return f"{FORECASTS}&week={n}#fc-week-{n}" if 1 <= n <= 4 else None


def forecast_panel(
    s: Any, settings: Settings, run: Any, week: str | None, brief: Any = None
) -> dict[str, Any] | None:
    """The forecast panel (part 1b), for a week card or the Ahead line: the item and its line,
    the chart (a ChartSpec from the stored forecast), what's driving it, how it is calculated,
    and the actions. A Limited-view week gets the short explanation instead. With `brief`, that
    brief's outlook (part 1c): what's driving it is only what's in the brief's scope."""
    import sqlalchemy as sa

    from othor.briefs import scope
    from othor.engine.store import read_json
    from othor.ontology.models import Spec
    from othor.web import run_cache

    got = _stored(settings, run, brief)
    o = got[1].get("outlook") if got else None
    if got is None or not o or not o.get("weeks"):
        return None
    files = got[0]
    sc = got[1].get("brief_scope") or {}
    w, item = _item(o, week)
    n = run.number
    head = {
        "week": w["week"],
        "kicker": f"{w['name']} · {w['dates']} · {w['label']}",
        "title": (item or {}).get("name") or (item or {}).get("title") or w["label"],
        "line": ol.plain_line(o["ahead_line"] if week == "ahead" and o.get("ahead") else w["line"]),
    }
    if item is None:
        return {**head, "kind": "empty", "text": ol.plain_line(w["line"])}
    if item.get("verdict") == "wide":
        return {**head, "kind": "wide", "text": ol.plain_line(item.get("why") or w["line"])}
    row = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
    spec = dict(row.compiled) if row else {}
    # the rows the outlook was made from: the selected forecast's from rules 11 (0.47.2)
    rows = ol.ahead_rows(read_json(files.outputs / weather.AHEAD), o)
    mine = run_cache.by_metric(files.series).get(str(item.get("metric") or ""), ())
    chart = ol.chart(spec, item, rows, list(mine), 12)  # only the item's metric is drawn
    metric = item.get("metric")
    findings = [
        f for f in read_json(files.outputs / "findings.json") or [] if scope.finding_in(spec, sc, f)
    ]
    driving = [
        i
        for i in weather.items(findings, spec, run.run_date)
        if (item["kind"] == "finding" and i.f.get("fingerprint") == item["key"])
        or (metric and i.f.get("metric") == metric)
    ][:4]
    mine = [r for r in rows if r["metric"] == metric]
    fr = next((r for r in mine if r["horizon"] == item.get("horizon")), mine[0] if mine else None)
    prov = []
    # the finding panel review (item 15, owner 7 Dec 2026): the plain rows in view; the method, its
    # parameters, the spec and the run behind "In detail"
    detail: list[tuple[str, str]] = []
    if fr is not None:
        method = f"{fr['method']} · exponential smoothing, {N.percent(ol.LEVEL)} band"
        if o.get("reads") == "selected":
            sel = ((read_json(files.outputs / "forecasts.json") or {}).get("selection") or {}).get(
                f"{metric}|week"
            ) or {}
            if sel.get("method"):
                method = f"{sel['method']} · the method chosen on its own past, 80% range"
        prov = [
            ("Weeks of history", N.show(N.count(int((fr.get("params") or {}).get("n") or 0)))),
        ]
        detail = [
            ("Method", method),
            ("Parameters", _params(fr, (spec.get("metrics", {}).get(metric) or {}).get("unit"))),
            ("Made", f"Run #{n:04d} · data to {fmt.day_month(dt.date.fromisoformat(fr['as_of']))}"),
        ]
    plan = (o.get("plans") or {}).get(metric or "")
    if plan and item["kind"] == "forecast":
        prov.append(("Plan", plan["how"]))
    detail += [
        ("Spec version", f"Business Model v{spec.get('ontology_version', '')}"),
        ("Run", f"#{n:04d} · {fmt.day_month(run.run_date)}"),
    ]
    goals = [g for g in spec.get("forecast", {}).get("goals", []) if g.get("metric") == metric]
    top_fp = driving[0].f.get("fingerprint") if driving else None
    return {
        **head,
        "kind": "forecast",
        "chart": chart,
        "driving": [
            {
                "title": weather._title(i.f),
                "money": money(i.money) if i.money else "",
                "href": f"/sweep/finding/{i.f.get('fingerprint')}?run={n}",
            }
            for i in driving
        ],
        "prov": prov,
        "prov_detail": detail,
        "sweep": f"/sweep/finding/{top_fp}?run={n}" if top_fp else None,
        "goal": f"/ontology?metric={metric}" if goals and metric else None,
    }


def metric_forecast_panel(
    s: Any, settings: Settings, run: Any, metric: str, ahead: list[dict[str, Any]], brief: Any
) -> dict[str, Any] | None:
    """One number's own forecast (owner, 6 Dec 2026): a What's ahead card opens it over the brief,
    in place. Everything is the issue's stored What's ahead row (its sentence, card, chart and
    how it was made, computed at the brief step), so the panel says what the card says; what's
    driving it is that number's findings in the brief's scope, from the run's stored findings.
    None when the issue has no forecast for `metric`."""
    import sqlalchemy as sa

    from othor.briefs import ahead as ah
    from othor.briefs import scope
    from othor.engine.store import read_json
    from othor.ontology.models import Spec

    row = next((r for r in ahead or [] if r.get("metric") == metric and r.get("says")), None)
    if row is None or run is None:
        return None
    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    got = weather.stored_brief(files, brief) if brief is not None else None
    sc = (got or {}).get("scope") or {}
    sp = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
    spec = dict(sp.compiled) if sp else {}
    findings = [
        f for f in read_json(files.outputs / "findings.json") or [] if scope.finding_in(spec, sc, f)
    ]
    driving = [
        i for i in weather.items(findings, spec, run.run_date) if i.f.get("metric") == metric
    ][:4]
    n = run.number
    warn = ah.weak(row)
    goals = [g for g in spec.get("forecast", {}).get("goals", []) if g.get("metric") == metric]
    top_fp = driving[0].f.get("fingerprint") if driving else None
    return {
        "kind": "metric",
        "kicker": "What’s ahead",
        "title": row["name"],
        "line": f"{row['says']} · {warn}" if warn else row["says"],
        "card": row.get("card"),
        "stored_chart": row.get("chart"),
        "driving": [
            {
                "title": weather._title(i.f),
                "money": money(i.money) if i.money else "",
                "href": f"/sweep/finding/{i.f.get('fingerprint')}?run={n}",
            }
            for i in driving
        ],
        # item 15: plain rows in view; the technical term, spec and run behind "In detail"
        "prov": [r for r in ah.about(row) if r[0] != "In detail"],
        "prov_detail": [
            *(("Method", r[1]) for r in ah.about(row) if r[0] == "In detail"),
            ("Spec version", f"Business Model v{spec.get('ontology_version', '')}"),
            ("Run", f"#{n:04d} · {fmt.day_month(run.run_date)}"),
        ],
        "sweep": f"/sweep/finding/{top_fp}?run={n}" if top_fp else None,
        "goal": f"/ontology?metric={metric}" if goals else None,
        "forecasts": f"/forecasts?number={metric}#fc-chart" if forecasts_on() else None,
    }


def picked_panel(settings: Settings, run: Any) -> dict[str, Any] | None:
    """ "How this was picked" (part 1b): the rule that picked today's scene in plain words, and
    the facts it used as links (the items → Sweep's Found tab, the nearest date → that finding,
    the run → its provenance)."""
    got = _stored(settings, run)
    if got is None:
        return None
    doc = got[1]
    f = doc.get("facts") or {}
    n = run.number
    near = f.get("nearest") or None
    facts: list[dict[str, Any]] = []
    if f.get("items"):
        facts.append(
            {
                "k": "Open items",
                "v": N.show(N.count(int(f["items"]))),
                "href": f"/sweep?run={n}&tab=findings",
            }
        )
    if Decimal(str(f.get("at_stake") or 0)) > 0:
        facts.append({"k": "At stake", "v": money(f["at_stake"]), "href": None})
    if near:
        facts.append(
            {
                "k": "Nearest date",
                "v": fmt.day_month(dt.date.fromisoformat(near["date"])),
                "href": f"/sweep/finding/{near['fingerprint']}?run={n}",
            }
        )
    if f.get("checks"):
        # 0.48: as Sweep's strip counts them (`figures.checks`), from the run's sweep document;
        # the stored facts (what the scene was picked from) stay as they are
        from othor import figures
        from othor.engine.store import read_json

        sweep = read_json(RunFiles(settings.runs_dir(run.company_id), run.id).outputs_json) or {}
        c = figures.checks((sweep.get("sweep") or {}).get("coverage") or [])
        facts.append(
            {
                "k": "Checks",
                "v": f"{N.count(c['ran'])} of {N.count(c['total'])} ran",
                "href": None,
            }
        )
    fp = (near or {}).get("fingerprint") or f.get("top")
    facts.append(
        {
            "k": "Run",
            "v": f"#{n:04d} · {fmt.day_month(run.run_date)}",
            "href": f"/sweep/finding/{fp}?run={n}&tab=run" if fp else f"/sweep?run={n}",
        }
    )
    s = weather.SCENES[doc["scene"]]
    return {
        "kicker": f"Today · {s.label}",
        "title": "How this was picked",
        "line": ol.plain_line(doc["line"]),
        "rule": weather.plain_rule(doc["rule"])
        if doc.get("rule")
        else weather.rule(doc["scene"], doc.get("settings") or {}),
        "why": [ol.plain_line(x) for x in doc.get("why") or []],
        "facts": facts,
    }
