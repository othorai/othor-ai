# SPDX-License-Identifier: Apache-2.0
"""Good direction on the Business Model page (0.40): the To review rows, the Numbers tab's
"Good when" and "Set by" columns, and the number panel's Good when field. Every figure on them
(open findings, money at stake, tiles, a suggested range) is computed by code."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core import fmt
from othor.core.config import Settings
from othor.core.numbers import N
from othor.core.staff import LEAD as STAFF_LEAD
from othor.engine.models import Proposal
from othor.home import directions_ai
from othor.ontology import good_direction as gd
from othor.ontology import service

MARK = {"up": "↑", "down": "↓", "range": "↔", "watch": "•"}
WORD = {"up": "Up", "down": "Down", "watch": "Just watch"}


def open_proposals(s: Session) -> list[Proposal]:
    return list(
        s.scalars(
            sa.select(Proposal)
            .where(Proposal.kind == directions_ai.KIND, Proposal.status == "open")
            .order_by(Proposal.created_at, Proposal.id)
        )
    )


def _input(m: dict[str, Any], v: Any, *, times: bool = False) -> str:
    """A range end as the owner types it (a percent as a percent, a multiple as itself), no
    grouping commas."""
    if v in (None, ""):
        return ""
    d = gd.in_unit(m, v, times=times).normalize()
    return f"{d:f}"


def unit_word(m: dict[str, Any], *, times: bool = False) -> str:
    if times:
        return "×"
    return gd.unit_word(m.get("unit"))


def _impact(key: str, findings: list[dict[str, Any]], headline: dict[str, list[str]]) -> str:
    """'Changes 2 open findings (₹7 L at risk today) · 1 tile on the Leadership brief', from
    the last night's open findings and the briefs' headline tiles; nothing: 'nothing open'."""
    from othor import figures
    from othor.engine.sweep_text import money

    mine = [f for f in figures.open_findings(findings) if f.get("metric") == key]
    total = sum((Decimal(str(f.get("money") or 0)) for f in mine), Decimal(0))
    parts = []
    if mine:
        n = len(mine)
        parts.append(
            f"{N.count(n)} open finding{'s' if n != 1 else ''}"
            + (f" ({money(total)} at risk today)" if total else "")
        )
    briefs = headline.get(key) or []
    if briefs:
        n = len(briefs)
        parts.append(
            f"{N.count(n)} tile{'s' if n != 1 else ''} on the {', '.join(sorted(briefs))} "
            f"brief{'s' if n != 1 else ''}"
        )
    return "Changes " + " · ".join(parts) if parts else "Changes nothing open today"


def headline_tiles(s: Session) -> dict[str, list[str]]:
    from othor.briefs import service as briefs

    out: dict[str, list[str]] = {}
    from othor import figures

    for b in figures.briefs(s):
        v = briefs.current(s, b)
        for k in (v.body if v else {}).get("headline") or []:
            out.setdefault(k, []).append(b.name)
    return out


def _findings(s: Session, settings: Settings, today: dt.date) -> list[dict[str, Any]]:
    from othor.web import sweep_view as sv

    runs = sv.detecting_runs(s)
    rv = sv.load(s, settings, runs[0], today) if runs else None
    return list(rv.shown) if rv else []


def review_rows(s: Session, settings: Settings, today: dt.date) -> list[dict[str, Any]]:
    """The open Good direction proposals as To review rows."""
    props = open_proposals(s)
    if not props:
        return []
    metrics = {r.key: dict(r.body or {}) for r in service.active(s, ["metric"])}
    found, tiles = _findings(s, settings, today), headline_tiles(s)
    rows = []
    for p in props:
        ev = p.evidence or {}
        key = str(ev.get("metric") or "")
        m = metrics.get(key)
        if m is None or m.get("good_when"):
            continue  # gone, or set on the number since
        times = gd.multiple(m, ev.get("low"), ev.get("high"))
        rows.append(
            {
                "id": str(p.id),
                "key": key,
                "name": str(m.get("name") or key),
                "kind": "Good direction",
                "text": p.text,
                "why": str(ev.get("reason") or ""),
                "changes": _impact(key, found, tiles),
                "from": "From its name" if ev.get("by") == "name" else "Othor AI · from its name",
                "confidence": "High" if ev.get("confidence") == "high" else "Low",
                "pick": str(ev.get("way") or "watch"),
                "choices": gd.choices(m),
                "can_range": gd.can_range(m),
                "low": _input(m, ev.get("low"), times=times),
                "high": _input(m, ev.get("high"), times=times),
                "unit": unit_word(m, times=times),
                "times": times,
            }
        )
    return rows


def note(s: Session, waiting: int) -> str | None:
    """'13 directions set from their names · 4 still to set': the quiet line under the size
    sentence (0.40.1). Both counts name what they count (0.47.2, ABG 4 Dec: "10 need you" read
    as a count of the whole To review tab, which also holds other proposals)."""
    if not waiting:
        return None
    named = sum(1 for r in service.active(s, ["metric"]) if (r.body or {}).get("good_by") == "name")
    lead = (
        f"{N.count(named)} direction{'s' if named != 1 else ''} set from "
        f"{'their names' if named != 1 else 'its name'} · "
    )
    if not named:
        return f"{N.count(waiting)} direction{'s' if waiting != 1 else ''} still to set"
    return lead + f"{N.count(waiting)} still to set"


def cell(
    body: dict[str, Any],
    goals: list[dict[str, Any]],
    key: str,
    waiting: Proposal | None,
    staff: bool = False,
) -> dict[str, Any]:
    """The Numbers tab's Good when and Set by for one number; `staff`: one of Othor AI's own
    people set it for the customer (owner, 27 Nov 2026), "Set up for you by Othor AI"."""
    g = gd.goal_way(goals, key)
    if g is not None:
        return {"mark": g, "text": WORD[g], "by": "Your goal"}
    way = body.get("good_when")
    if way:
        by = body.get("good_by")
        at = body.get("good_at")
        who = {
            "name": "From its name",
            "othor_ai": "Othor AI’s suggestion, applied",
        }.get(
            str(by),
            (STAFF_LEAD if staff else "You")
            + (f", {fmt.day_month(dt.date.fromisoformat(str(at)))}" if at else ""),
        )
        text = (
            "Range " + gd.range_text(body, body["good_low"], body["good_high"])
            if way == "range"
            else WORD[way]
        )
        return {"mark": way, "text": text, "by": who}
    if waiting is not None:
        ev = waiting.evidence or {}
        w = str(ev.get("way") or "watch")
        sug = "Othor AI suggests" if ev.get("by") != "name" else "Its name suggests"
        if w == "range" and ev.get("low") is not None:
            what = f"a range, {gd.range_text(body, ev['low'], ev['high'])}"
        else:
            what = {"up": "up", "down": "down", "range": "a range", "watch": "just watch it"}[w]
        return {"mark": "waiting", "text": "Waiting for you", "by": f"{sug} {what}"}
    return {"mark": "none", "text": "Not set", "by": "—"}


def cells(s: Session, spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    from othor.core import staff
    from othor.engine.detectors.common import spec_goals

    goals = spec_goals(spec)
    waiting = {str((p.evidence or {}).get("metric")): p for p in open_proposals(s)}
    ours = staff.actors(s)
    return {
        r.key: cell(dict(r.body or {}), goals, r.key, waiting.get(r.key), r.created_by in ours)
        for r in service.active(s, ["metric"])
    }


def field(
    s: Session,
    body: dict[str, Any],
    key: str,
    spec: dict[str, Any],
    points: list[Any],
    today: dt.date,
) -> dict[str, Any]:
    """The number panel's Good when: the select, the range's ends (the setting's, else its own
    usual level over the last 12 months, computed by code) and the (i) text."""
    from othor.engine.detectors.common import spec_goals

    goals = spec_goals(spec)
    g = gd.goal_way(goals, key)
    way = body.get("good_when") or ""
    low, high = body.get("good_low"), body.get("good_high")
    usual = None
    if gd.can_range(body):
        usual = directions_ai.suggested_range(body, key, points, today)
    if low is None and usual is not None:
        low, high = usual
    info = "Up or down: a move the good way is good news, with nothing at risk."
    info += " Best within a range: leaving it on either side is a risk; coming back is good news."
    info += " Just watch it: you hear when it moves a lot, with no money attached."
    if usual is not None:
        info += f" Its usual level over the last 12 months is {gd.range_text(body, *usual)}."
    if g is not None:
        info += f" Your goal sets it now: good when {'up' if g == 'up' else 'down'}."
    choices = ([] if way else [("", "Not set")]) + gd.choices(body)
    times = gd.multiple(body, low, high)
    return {
        "way": way,
        "choices": choices,
        "can_range": gd.can_range(body),
        "low": _input(body, low, times=times),
        "high": _input(body, high, times=times),
        "unit": unit_word(body, times=times),
        "times": times,
        "info": info,
        "goal": g,
    }


_TIMES_SIGN = ("×", "x", "X")


def parse(
    body: dict[str, Any], way: str, low: str, high: str, *, times: bool = False
) -> tuple[Decimal | None, ...]:
    """The form's range ends in the stored unit; ValueError when a range lacks them. `times`:
    the form showed a multiple (#174), as does an end typed with ×."""
    if way != "range":
        return None, None
    ends = [x.replace(",", "").strip() for x in (low, high)]
    if body.get("unit") == "ratio" and any(e.endswith(_TIMES_SIGN) for e in ends):
        times = True
    ends = [e.rstrip("×xX ").strip() for e in ends]
    try:
        lo = gd.from_unit(body, Decimal(ends[0]), times=times)
        hi = gd.from_unit(body, Decimal(ends[1]), times=times)
    except (ArithmeticError, ValueError) as e:
        raise ValueError("Enter both ends of the range") from e
    if lo >= hi:
        raise ValueError("The low end of the range has to be below the high end")
    return lo, hi
