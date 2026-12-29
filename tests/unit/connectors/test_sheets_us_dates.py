# SPDX-License-Identifier: Apache-2.0
"""#385 (14 Dec 2026): Google Sheets in en_US write M/D/YYYY ("11/21/2026", "11/7/2026") and
headers in "($K)". A slash column whose days run past 12 in the second place is month-first,
read as one format; a column that never says stays day-first, as before."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.connectors.sheets.detect import detect, needs_check
from othor.connectors.sheets.extract import extract

TODAY = dt.date(2026, 12, 14)


def _sheet(dates: list[str], head: str = "Sales ($K)") -> dict:
    return {
        "properties": {"title": "Sales by region"},
        "values": [["Week ending", "Region", head]]
        + [[d, "Southwest", f"{400 + i}.5"] for i, d in enumerate(dates)],
    }


def test_us_dates_are_read_month_first() -> None:
    sheet = _sheet(["11/7/2026", "11/14/2026", "11/21/2026", "12/5/2026"])
    s = detect(sheet, today=TODAY)
    week = next(c for c in s.data_columns if c.header == "Week ending")
    assert week.kind == "date" and week.date_formats == ("mm/dd/yyyy",)
    assert not needs_check(s) or s.yearless is None
    df = extract(sheet, s, today=TODAY)
    assert [d.isoformat() for d in df["week_ending"]] == [
        "2026-11-07", "2026-11-14", "2026-11-21", "2026-12-05",
    ]  # fmt: skip
    assert s.newest_date == dt.date(2026, 12, 5)


def test_dollar_thousands_in_a_header() -> None:
    sheet = _sheet(["11/14/2026", "11/21/2026"])
    s = detect(sheet, today=TODAY)
    sales = next(c for c in s.data_columns if c.header == "Sales ($K)")
    assert sales.kind == "number" and sales.unit == "thousand"
    df = extract(sheet, s, today=TODAY)
    assert df.iloc[0, 2] == Decimal("400500")
    s2 = detect(_sheet(["11/14/2026"], "Sales ($M)"), today=TODAY)
    assert next(c for c in s2.data_columns if c.header == "Sales ($M)").unit == "million"


def test_day_first_columns_are_unchanged() -> None:
    s = detect(_sheet(["07/11/2026", "14/11/2026", "21/11/2026"], "Sales (₹ L)"), today=TODAY)
    week = next(c for c in s.data_columns if c.header == "Week ending")
    assert week.date_formats == ("dd/mm/yyyy",)
    df = extract(_sheet(["07/11/2026", "14/11/2026", "21/11/2026"], "Sales (₹ L)"), s, today=TODAY)
    assert df["week_ending"].iloc[0] == dt.date(2026, 11, 7)
    # a column that never says which comes first stays day-first, as before
    s = detect(_sheet(["01/11/2026", "08/11/2026"]), today=TODAY)
    assert next(c for c in s.data_columns if c.header == "Week ending").date_formats == (
        "dd/mm/yyyy",
    )
