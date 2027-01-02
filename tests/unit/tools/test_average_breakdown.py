# SPDX-License-Identifier: Apache-2.0
"""#369: a breakdown reads each stored average separately, regardless of sample size."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from statistics import mean
from types import SimpleNamespace

import pytest

from othor.engine.store import Point
from othor.tools import answers as A


def _point(month: int, value: int, plant: str | None = None) -> Point:
    return Point(
        "m", "month", "plant" if plant else "", plant, dt.date(2026, month, 1), Decimal(value)
    )


@pytest.fixture
def report(monkeypatch):
    def answer(
        points,
        *,
        name="Dispatch time",
        kind="flow",
        agg="avg",
        start="2026-01",
        end="2026-02",
        by="plant",
    ):
        entry = {
            "name": name,
            "kind": kind,
            "grain": "month",
            "agg": agg,
            "unit": "days" if agg == "avg" else "inr",
            "breakdowns": ["plant"],
        }
        rec = SimpleNamespace(key="m", body=entry)
        spec = {"metrics": {"m": entry}, "breakdowns": {"plant": {"name": "Plant"}}}
        rd = SimpleNamespace(run=SimpleNamespace(run_date=dt.date(2026, 5, 1)), spec=spec)
        monkeypatch.setattr(A, "_one", lambda *_: (rec, None))
        monkeypatch.setattr(A, "_rd", lambda _: rd)
        monkeypatch.setattr(A, "_points", lambda *_: points)
        monkeypatch.setattr(A, "_provenance", lambda *_: {})
        monkeypatch.setattr(A, "number_provenance", lambda *_: {})
        args = {"metric": "m", "by": by, "period": start, "until": end}
        return A._breakdown(SimpleNamespace(), args)

    return answer


@pytest.mark.parametrize(("jan", "feb"), [([1, 3], [3, 5]), ([2], [3, 4, 5])])
def test_monthly_averages_stay_separate(report, jan, feb):
    # The report receives only the monthly points, without observation counts.
    points = [
        _point(month, mean(values), plant)
        for month, values in enumerate((jan, feb), 1)
        for plant in (None, "East")
    ]
    card = report(points)
    assert card.facts == [("Dispatch time · Jan 2026", "2 d"), ("Dispatch time · Feb 2026", "4 d")]
    assert card.table == {
        "columns": ["Plant", "Jan 2026", "Feb 2026"],
        "lines": [["East", "2 d", "4 d"]],
        "total": ["Overall", "2 d", "4 d"],
    }


def test_plant_averages_have_no_shares(report):
    card = report([_point(1, 2), _point(1, 1, "East"), _point(1, 3, "West")], end="")
    assert card.table == {
        "columns": ["Plant", "Dispatch time"],
        "lines": [["West", "3 d"], ["East", "1 d"]],
        "total": ["Overall", "2 d"],
    }


def test_averages_beyond_the_table_limit_are_never_summed(report):
    points = [_point(1, 6)] + [_point(1, i, f"P{i}") for i in range(1, 12)]
    table = report(points, end="").table
    assert len(table["lines"]) == A.MAX_PARTS
    assert "rest" not in table


def test_missing_month_and_missing_plant_have_no_made_up_average(report):
    points = [_point(1, 2), _point(1, 2, "East"), _point(3, 4), _point(3, 4, "West")]
    table = report(points, end="2026-03").table
    assert table["columns"] == ["Plant", "Jan 2026", "Mar 2026"]
    assert table["lines"] == [["East", "2 d", "—"], ["West", "—", "4 d"]]
    for by in ("plant", "region"):
        partial = report(points, start="2026-02", end="2026-03", by=by)
        assert partial.facts == [("Dispatch time · Mar 2026", "4 d")]
    missing = report(points, start="2026-02", end="")
    assert missing.empty and not missing.facts and missing.table is None


def test_snapshot_average_keeps_the_closing_value_without_shares(report):
    points = [_point(1, 2), _point(2, 4), _point(1, 2, "West"), _point(2, 4, "West")]
    card = report(points, kind="snapshot")
    assert card.table == {
        "columns": ["Plant", "Dispatch time"],
        "lines": [["West", "4 d"]],
        "total": ["Overall", "4 d"],
    }


def test_unavailable_breakdown_also_keeps_monthly_averages_separate(report):
    card = report([_point(1, 2), _point(2, 4), _point(3, 6)], by="region", end="2026-03")
    assert card.facts == [
        ("Dispatch time · Jan 2026", "2 d"),
        ("Dispatch time · Feb 2026", "4 d"),
        ("Dispatch time · Mar 2026", "6 d"),
    ]
    assert card.table["lines"] == [["All regions", "2 d", "4 d", "6 d"]]
    assert "12 d" not in card.data["not_yet"]["lead"]


@pytest.mark.parametrize(
    ("name", "kind", "whole", "lines"),
    [
        ("Revenue", "flow", "₹100", [["West", "₹70", "70%"], ["East", "₹30", "30%"]]),
        ("Balance", "snapshot", "₹60", [["West", "₹45", "75%"], ["East", "₹15", "25%"]]),
    ],
)
def test_revenue_adds_and_balances_close_with_shares(report, name, kind, whole, lines):
    points = [
        _point(1, 40),
        _point(1, 25, "West"),
        _point(1, 15, "East"),
        _point(2, 60),
        _point(2, 45, "West"),
        _point(2, 15, "East"),
    ]
    card = report(points, name=name, kind=kind, agg="sum")
    assert card.facts[0] == (f"{name} · Jan–Feb 2026", whole)
    assert card.table == {
        "columns": ["Plant", name, "Share"],
        "lines": lines,
        "total": ["Total", whole, ""],
    }
