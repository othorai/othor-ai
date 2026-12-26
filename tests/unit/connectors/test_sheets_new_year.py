# SPDX-License-Identifier: Apache-2.0
"""#312: a date written without a year takes the year that puts it closest to the row's own full
date, so an order in December delivered on "5 Jan" is delivered in the next year."""

from __future__ import annotations

import datetime as dt

import pytest

from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import extract, extract_counted

TODAY = dt.date(2027, 1, 20)


def _sheet(head: list[str], *rows: list[str]) -> dict:
    return {
        "properties": {"title": "Orders"},
        "values": [[*head, "Units"], *([*r, str(i + 1)] for i, r in enumerate(rows))],
    }


def _read(sheet: dict, column: str, today: dt.date = TODAY) -> list[str | None]:
    df = extract(sheet, detect(sheet, today=today), today=today)
    return [d.isoformat() if d else None for d in df[column]]


@pytest.mark.parametrize(
    ("order", "delivery", "want"),
    [
        ("28 Dec 2026", "5 Jan", "2027-01-05"),  # December order, January delivery
        ("2026-12-28", "Tue 5 Jan", "2027-01-05"),
        ("5 Jan 2027", "28 Dec", "2026-12-28"),  # January order, December date
        ("10 Aug 2026", "14 Aug", "2026-08-14"),  # nowhere near New Year
        ("1 Jan 2027", "31 Dec", "2026-12-31"),
        ("31 Dec 2026", "1 Jan", "2027-01-01"),
    ],
)
def test_the_year_closest_to_the_rows_full_date(order, delivery, want):
    sheet = _sheet(["Order date", "Delivery"], [order, delivery])
    assert _read(sheet, "delivery") == [want]
    # the same with the full date in the second column
    sheet = _sheet(["Delivery", "Order date"], [delivery, order])
    assert _read(sheet, "delivery") == [want]


def test_a_week_that_starts_in_the_year_before_its_month():
    sheet = _sheet(["Month", "Week"], ["Dec 2026", "Mon 21 Dec"], ["Jan 2027", "Mon 28 Dec"])
    assert _read(sheet, "week") == ["2026-12-21", "2026-12-28"]


def test_a_month_first_column_is_compared_month_first():
    """12/1/2026 is 1 December in this column, not 12 January."""
    sheet = _sheet(["Order date", "Delivery"], ["12/28/2026", "4 Jan"], ["12/1/2026", "4 Jan"])
    assert _read(sheet, "delivery") == ["2027-01-04", "2027-01-04"]


def test_a_row_with_no_other_date_is_read_from_the_tab_order():
    sheet = _sheet(["Delivery", "City"], ["28 Dec", "Pune"], ["5 Jan", "Pune"])
    assert _read(sheet, "delivery") == ["2026-12-28", "2027-01-05"]
    # beside rows that have one
    sheet = _sheet(["Order date", "Delivery"], ["28 Dec 2026", "5 Jan"], ["", "12 Jan"])
    assert _read(sheet, "delivery") == ["2027-01-05", "2027-01-12"]


def test_29_february_is_never_moved_to_another_year():
    sheet = _sheet(["Order date", "Delivery"], ["28 Dec 2027", "29 Feb"], ["5 Jan 2027", "29 Feb"])
    today = dt.date(2028, 3, 10)
    df, unread = extract_counted(sheet, detect(sheet, today=today), today=today)
    assert list(df["delivery"]) == [dt.date(2028, 2, 29), None]  # no such day in 2027
    assert unread == {"Delivery": 1}
