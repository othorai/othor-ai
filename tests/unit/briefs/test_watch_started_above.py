# SPDX-License-Identifier: Apache-2.0
"""#207 (tester, 29 Nov 2026): a watch started while its number is already past its limit is
raised on its first night exactly as a watch that crosses: Sweep's Watching tab says "Above the
limit", and the brief made from the same night has it in its Watching line and as an Action plan
step. The night reads the level, never a crossing (watches.evaluate); the brief and the Action
plan read the night's statuses (assemble, actions, words.actions)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.briefs import words
from othor.briefs.assemble import assemble
from othor.engine import watches
from othor.engine.detectors.base import SeriesIndex
from othor.engine.store import Point

RUN = dt.date(2026, 11, 29)
SPEC = {
    "metrics": {
        "operating_expenses": {
            "name": "Operating expenses",
            "unit": "inr",
            "grain": "month",
            "kind": "flow",
            "status": "active",
        },
    },
    "forecast": {"goals": []},
    "detectors": {"materiality_inr": "500000"},
}
# the default Leadership brief, as the first run makes it (service.ensure_default)
LEADERSHIP = {
    "id": "b1",
    "number": 1,
    "name": "Leadership",
    "question": "Are we on track?",
    "scope": {"metrics": None, "exclude": {}},
    "headline": ["operating_expenses"],
    "ask_owner": "top_item",
    "goals": [],
    "time": "06:00",
    "default": True,
}
# as Change with Othor AI starts one (chat.changes.apply): a month's value, no owner
WATCH = {
    "id": "w1",
    "label": "Operating expenses above ₹20 L",
    "indicator": {"kind": "value", "metric": "operating_expenses", "grain": "month"},
    "threshold": "2000000",
    "direction": "above",
    "owner_name": "",
    "since": RUN.isoformat(),
    "from_finding": None,
}


def _points() -> list[Point]:
    out, d = [], dt.date(2025, 12, 1)
    for v in [1_800_000] * 11 + [3_597_710]:  # already above ₹20 L when the watch starts
        out.append(Point("operating_expenses", "month", "", None, d, Decimal(v)))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def _night(previous: dict[str, dict[str, str]]) -> list[dict]:
    return watches.evaluate([WATCH], SeriesIndex(_points()), [], previous, RUN)


def _issue(status: list[dict]) -> dict:
    ind = {WATCH["id"]: WATCH}
    ws = [{**w, **{k: ind[w["id"]][k] for k in ("indicator", "from_finding")}} for w in status]
    return assemble(
        SPEC,
        LEADERSHIP,
        run_date=RUN,
        findings=[],
        watches=ws,
        goals=[],
        record=[],
        points=_points(),
        sweep_counts={"findings": 0},
        tests=13,
    )


def test_a_watch_started_above_its_limit_is_breached_on_its_first_night():
    (w,) = _night({})  # no status before: it has never been checked
    assert w["status"] == "breached"
    assert w["breached_since"] == (RUN - dt.timedelta(days=1)).isoformat()


def test_its_first_brief_has_it_in_watching_and_in_the_action_plan():
    issue = _issue(_night({}))
    assert issue["quiet"]  # nothing found tonight: only the watch needs the owner
    assert [w["id"] for w in issue["watching"]] == ["w1"]
    steps = words.actions(issue, None)
    assert [a["key"] for a in steps] == ["watch:w1"]
    assert steps[0]["status"] == "Above the limit"
    assert steps[0]["said"] == (
        "Look into why operating expenses above ₹20 L reads ₹36 L, above your limit of ₹20 L."
    )


def test_started_above_reads_the_same_as_a_crossing():
    started = _issue(_night({}))
    crossed = _issue(_night({"w1": {"status": "within", "breached_since": None}}))
    assert started["watching"] == crossed["watching"]
    assert started.get("actions") == crossed.get("actions")
