# SPDX-License-Identifier: Apache-2.0
"""0.43.2 (1 Dec live check, the overdue question): the answer tools' small parts.

A snapshot number's weekly series reaches the latest stored day (the weekly points of a balance
stopped at 27 Sep while its daily snapshots ran on to November); a day picks the week holding
it; one money formatter in a column ("+₹41,328" beside "₹3.51 L" was two styles); a breakdown
value never shows as a raw lower-case code; a possessive on a name ending in s; the chart's bars
carry their money with its unit."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from othor.engine.store import Point
from othor.tools import Refused
from othor.tools import answers as A


def _p(metric: str, grain: str, day: dt.date, v: str, by: str = "", bv: str | None = None):
    return Point(metric, grain, by, bv, day, D(v), False)._replace(complete=True)


def test_a_day_picks_the_week_that_holds_it() -> None:
    weeks = {dt.date(2026, 10, 12): D(1), dt.date(2026, 10, 19): D(2), dt.date(2026, 10, 26): D(3)}
    assert A.pick_period(weeks, "2026-10-21") == dt.date(2026, 10, 19)
    with pytest.raises(Refused):
        A.pick_period(weeks, "19 Oct")


def test_a_balance_weekly_series_reaches_its_latest_day() -> None:
    """Weekly points stop at 27 Sep (back-filled Sundays), daily snapshots go on to November:
    the weeks after are the last day of each complete week, never silently the 27 Sep week."""
    pts = [
        _p("overdue", "week", dt.date(2026, 9, 21), "50"),
        _p("overdue", "week", dt.date(2026, 9, 28), "52"),
    ]
    day = dt.date(2026, 9, 29)
    while day <= dt.date(2026, 11, 3):
        v = "60" if day < dt.date(2026, 10, 19) else "97"
        pts.append(_p("overdue", "day", day, v))
        day += dt.timedelta(days=1)
    e = {"kind": "snapshot", "grain": "week"}
    tot = A.series(pts, "overdue", "week", e, run_date=dt.date(2026, 11, 4))
    assert max(tot) == dt.date(2026, 10, 26)  # the week of 2 Nov isn't complete on 4 Nov
    assert tot[dt.date(2026, 10, 19)] == D("97")
    assert tot[dt.date(2026, 10, 12)] == D("60")
    assert tot[dt.date(2026, 9, 28)] == D("52")  # a stored week is kept as stored


def test_a_flow_series_is_left_as_stored() -> None:
    pts = [
        _p("rev", "month", dt.date(2026, 9, 1), "10"),
        _p("rev", "day", dt.date(2026, 10, 3), "1"),
    ]
    tot = A.series(pts, "rev", "month", {"grain": "month"}, run_date=dt.date(2026, 11, 1))
    assert tot == {dt.date(2026, 9, 1): D("10")}


def test_one_money_style_in_a_column() -> None:
    col = A.money_column("inr", [D("41328"), D("351000"), D("-12000000")], signed_=True)
    assert col == ["+₹0.41 L", "+₹3.51 L", "−₹1.2 Cr"]
    assert A.money_column("inr", [D("41328"), D("900")]) == ["₹41,328", "₹900"]


def test_a_breakdown_value_is_never_a_raw_code() -> None:
    rd = SimpleNamespace(spec={"breakdowns": {"segment": {"name": "Segment"}}})
    assert A.value_name(rd, "segment", "key") == "Key"
    assert A.value_name(rd, "segment", "small_business") == "Small business"
    assert A.value_name(rd, "segment", "South") == "South"
    rd2 = SimpleNamespace(
        spec={"breakdowns": {"segment": {"name": "Segment", "values": {"key": "Key accounts"}}}}
    )
    assert A.value_name(rd2, "segment", "key") == "Key accounts"


def test_possessive() -> None:
    assert A.possessive("South") == "South's"
    assert A.possessive("31–60 days") == "31–60 days'"


def test_the_bars_say_their_money_with_its_unit() -> None:
    spec = A.contribution_chart(
        "overdue",
        "Overdue",
        "inr",
        "Lateness",
        [("0–30 days", D("-1300000")), ("31–60 days", D("1100000"))],
        D("-200000"),
        "week of 27 Sep",
        "week of 20 Sep",
    )
    assert spec is not None
    labels = [c.get("label") for c in spec["categories"]]
    assert labels == ["−₹13 L", "+₹11 L", "−₹2 L"]
    assert spec["unit"]["scale"] != "cr"  # lakh for changes under a crore
