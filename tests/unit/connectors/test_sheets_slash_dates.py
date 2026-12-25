# SPDX-License-Identifier: Apache-2.0
"""Slash dates the text alone can't settle: #308 (one column holds "11/21/2026" and
"22/12/2026": both are read, and the tab is flagged) and #310 (a US sheet's month starts, 1/1,
2/1 … 12/1: Google's own day behind the text says which part is the month)."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest

from othor.connectors.sheets.client import (
    SHEETS_MIME,
    GoogleSheetsClient,
    month_first,
    unsettled_columns,
)
from othor.connectors.sheets.detect import MONTH_FIRST, detect, needs_check
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 25)
MONTHS = [f"{m}/1/2026" for m in range(1, 13)]


def _tab(dates: list[str]) -> dict[str, Any]:
    return {
        "properties": {"title": "It's sales"},
        "values": [["Month", "Sales ($)"]] + [[d, str(100 + i)] for i, d in enumerate(dates)],
    }


@pytest.mark.parametrize("first", ["11/21/2026", "11/21/2025"])
@pytest.mark.parametrize("turned", [False, True])
def test_a_column_with_both_orders_reads_both_and_is_flagged(first: str, turned: bool) -> None:
    dates = [first, "22/12/2026"]
    sheet = _tab(dates[::-1] if turned else dates)
    s = detect(sheet, today=TODAY)
    assert s.kind == "table" and s.newest_date == dt.date(2026, 12, 22)
    assert s.columns[0].date_formats == ("dd/mm/yyyy", "mm/dd/yyyy") and needs_check(s)
    df, unread = extract_counted(sheet, s, today=TODAY)
    assert set(df["month"]) == {dt.date(int(first[-4:]), 11, 21), dt.date(2026, 12, 22)}
    assert unread == {}


def _serial(d: dt.date) -> int:
    return (d - dt.date(1899, 12, 30)).days


def _google(dates: list[str], held: list[Any], asked: list[httpx.Request]) -> GoogleSheetsClient:
    """The real client over a stand-in for Google's API."""

    def reply(r: httpx.Request) -> httpx.Response:
        asked.append(r)
        if "/drive/" in r.url.path:
            return httpx.Response(200, json={"id": "f", "name": "Sales", "mimeType": SHEETS_MIME})
        if "values:batchGet" not in str(r.url):
            return httpx.Response(200, json={"sheets": [{"properties": {"title": "It's sales"}}]})
        if r.url.params["valueRenderOption"] == "UNFORMATTED_VALUE":
            return httpx.Response(200, json={"valueRanges": [{"values": [["Month", *held]]}]})
        return httpx.Response(200, json={"valueRanges": [{"values": _tab(dates)["values"]}]})

    return GoogleSheetsClient("t", httpx.Client(transport=httpx.MockTransport(reply)))


def _read(dates: list[str], held: list[Any]) -> tuple[list[dt.date], list[httpx.Request]]:
    asked: list[httpx.Request] = []
    sheet = _google(dates, held, asked).get("f")["sheets"][0]
    s = detect(sheet, today=TODAY)
    df, unread = extract_counted(sheet, s, today=TODAY)
    assert unread == {}
    return list(df["month"]), asked


def test_a_us_sheets_month_starts_are_months() -> None:
    want = [dt.date(2026, m, 1) for m in range(1, 13)]
    got, asked = _read(MONTHS, [_serial(d) for d in want])
    assert got == want
    second = [r for r in asked if r.url.params.get("valueRenderOption") == "UNFORMATTED_VALUE"]
    # one more read, of the one column in question
    assert [r.url.params.get_list("ranges") for r in second] == [["'It''s sales'!A:A"]]


def test_a_day_first_sheet_stays_day_first() -> None:
    want = [dt.date(2026, 1, d) for d in range(1, 13)]
    assert _read(MONTHS, [_serial(d) for d in want])[0] == want
    # dates typed as text: nothing says, so day-first as before
    assert _read(MONTHS, list(MONTHS))[0] == want


def test_a_column_a_date_settles_is_not_asked_about() -> None:
    got, asked = _read(["11/7/2026", "11/21/2026"], [])
    assert got == [dt.date(2026, 11, 7), dt.date(2026, 11, 21)]
    assert not any(r.url.params.get("valueRenderOption") == "UNFORMATTED_VALUE" for r in asked)


def test_which_columns_are_unsettled() -> None:
    assert unsettled_columns([["Day", "n"], ["2/1/2026", "4"], ["3/1/2026", "5"]]) == [0]
    assert unsettled_columns([["Day"], ["2/1/2026"], ["13/1/2026"]]) == []
    # dates that disagree, or read the same both ways, say nothing
    feb, jan = _serial(dt.date(2026, 2, 1)), _serial(dt.date(2026, 1, 2))
    assert not month_first(["2/1/2026", "2/1/2026"], [feb, jan])
    assert not month_first(["1/1/2026"], [_serial(dt.date(2026, 1, 1))])


def test_the_tab_says_which_columns_are_month_first() -> None:
    sheet = {**_tab(MONTHS), MONTH_FIRST: [0]}
    s = detect(sheet, today=TODAY)
    assert s.columns[0].date_formats == ("mm/dd/yyyy",) and s.newest_date == dt.date(2026, 12, 1)
