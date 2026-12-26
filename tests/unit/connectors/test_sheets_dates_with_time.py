# SPDX-License-Identifier: Apache-2.0
"""Dates that carry a time, as a Google Forms response sheet writes them ("21/11/2026 10:30:00"),
and dates with a month name between dashes ("21-Nov-2026"): read as dates, not text (#326)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from othor.connectors.sheets.client import month_first, unsettled_columns
from othor.connectors.sheets.detect import MONTH_FIRST, detect, needs_check
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 25)
DAYS = [dt.date(2026, 11, 21), dt.date(2026, 11, 22), dt.date(2026, 12, 1)]


def _tab(cells: list[str]) -> dict[str, Any]:
    return {
        "properties": {"title": "Orders"},
        "values": [["When", "Customer", "Amount (₹)"]] + [[c, "Acme", "1,000"] for c in cells],
    }


@pytest.mark.parametrize(
    "cells",
    [
        ["21/11/2026 10:30:00", "22/11/2026 11:05:12", "01/12/2026 09:00:00"],
        ["11/21/2026 10:30:00", "11/22/2026 9:05:12", "12/1/2026 23:59:59"],
        ["11/21/2026 10:30 AM", "11/22/2026 1:05 pm", "12/1/2026 12:00:00 PM"],
        ["2026-11-21 10:30", "2026-11-22 11:05", "2026-12-01 00:00"],
        ["21-11-2026 10:30:00", "22-11-2026", "01-12-2026 09:00:00"],
        ["21 Nov 2026 10:30:00", "22 November 2026 11:05", "1 Dec 2026 9:00"],
        ["21-Nov-2026", "22-Nov-2026", "01-Dec-2026"],
        ["21-nov-2026", "22-November-2026", "1-DEC-2026"],
        ["21-Nov-2026 10:30:00", "22-Nov-2026 11:05:12", "01-Dec-2026 09:00:00"],
    ],
)
def test_the_day_is_read_and_the_time_dropped(cells: list[str]) -> None:
    sheet = _tab(cells)
    s = detect(sheet, today=TODAY)
    assert s.columns[0].kind == "date" and s.newest_date == DAYS[-1]
    assert s.kind == "table" and not needs_check(s)
    df, unread = extract_counted(sheet, s, today=TODAY)
    assert list(df["when"]) == DAYS and unread == {}


def test_a_date_without_a_year_takes_one_with_its_time_dropped() -> None:
    sheet = _tab(["21 Nov 10:30", "22 Nov 11:05", "1 Dec 09:00"])
    s = detect(sheet, today=TODAY)
    assert s.columns[0].kind == "date"
    assert list(extract_counted(sheet, s, today=TODAY)[0]["when"]) == DAYS


def test_us_dates_that_could_be_either_still_follow_the_day_google_holds() -> None:
    cells = ["2/1/2026 10:30:00", "3/1/2026 11:05:12"]
    held = [46054.4375, 46082.4619]  # 1 Feb and 1 Mar 2026, the time as a part of the day
    sheet = _tab(cells)
    assert unsettled_columns(sheet["values"]) == [0]
    assert month_first(cells, held)
    sheet[MONTH_FIRST] = [0]
    s = detect(sheet, today=TODAY)
    got = list(extract_counted(sheet, s, today=TODAY)[0]["when"])
    assert got == [dt.date(2026, 2, 1), dt.date(2026, 3, 1)]


@pytest.mark.parametrize(
    "cells",
    [
        ["10:30:00", "11:05:12", "09:00:00"],  # a time alone has no day
        ["21/11/2026 25:00", "22/11/2026 10:75", "01/12/2026 9"],  # not times
        ["12-Marble-2026", "14-Decor-2026", "15-Mayur-2026"],  # item codes
        ["45-Nov-2026", "99-Nov-2026", "00-Dec-2026"],  # no such day
        ["21/11/2026 10:30 Pune", "22/11/2026 11:05 Delhi", "01/12/2026 09:00 Goa"],
    ],
)
def test_text_that_only_looks_like_a_date_stays_text(cells: list[str]) -> None:
    assert detect(_tab(cells), today=TODAY).columns[0].kind == "text"


def test_numbers_beside_the_dates_stay_numbers() -> None:
    s = detect(_tab(["21-Nov-2026 10:30:00", "22-Nov-2026 11:05:12"]), today=TODAY)
    assert [c.kind for c in s.columns] == ["date", "text", "number"]
