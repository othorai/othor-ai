# SPDX-License-Identifier: Apache-2.0
"""A customer whose name starts with "Total" is data, not a total row (#294).

"Total", "Grand total" or "Subtotal", alone or with only a period or a count after it ("Total Dec
2026", "Total (12 orders)"), is always a total. Any other label ("Total Environment Pvt Ltd") is
data when its row has its own date, and a total when it has none.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 10)
ACME = ["Acme", "2026-12-01", "100"]
BETA = ["Beta", "2026-12-03", "200"]
TOTAL_ENV = ["Total Environment Pvt Ltd", "2026-12-02", "5000"]


def _read(*rows: list[str]) -> tuple[list[int], list[str], Decimal, dict[str, int]]:
    """The tab's total rows, and the customers, amount and unread cells that reach the numbers."""
    sheet = {
        "properties": {"title": "Invoices"},
        "values": [["Customer", "Date", "Amount (₹)"], *rows],
    }
    s = detect(sheet, today=TODAY)
    df, unread = extract_counted(sheet, s, today=TODAY)
    return s.total_rows, list(df["customer"]), sum(df["amount"], Decimal(0)), unread


def test_a_customer_named_total_in_the_middle_is_data() -> None:
    names = ["Acme", "Total Environment Pvt Ltd", "Beta"]
    assert _read(ACME, TOTAL_ENV, BETA) == ([], names, Decimal(5300), {})


def test_a_customer_named_total_at_the_end_is_data() -> None:
    names = ["Acme", "Beta", "Total Environment Pvt Ltd"]
    assert _read(ACME, BETA, TOTAL_ENV) == ([], names, Decimal(5300), {})


def test_a_customer_named_total_stays_above_the_total_row() -> None:
    names = ["Acme", "Beta", "Total Environment Pvt Ltd"]
    got = _read(ACME, BETA, TOTAL_ENV, ["Total", "", "5300"])
    assert got == ([5], names, Decimal(5300), {})


@pytest.mark.parametrize("date", ["", "2026-12-03"])
@pytest.mark.parametrize(
    "label",
    [
        "Total",
        "TOTAL",
        "Total:",
        "Grand total",
        "Subtotal",
        "Sub total",
        "Sub-total",
        " Sub total : ",
    ],
)
def test_a_plain_label_is_a_total_with_or_without_a_date(label: str, date: str) -> None:
    row = [label, date, "300"]
    assert _read(ACME, row, BETA) == ([3], ["Acme", "Beta"], Decimal(300), {})
    assert _read(ACME, BETA, row) == ([4], ["Acme", "Beta"], Decimal(300), {})


@pytest.mark.parametrize("date", ["", "2026-12-31"])
@pytest.mark.parametrize(
    "label",
    [
        "Total Dec 2026",
        "TOTAL DEC 2026",
        "Total - December",
        "Total for December",
        "Total Dec-26",
        "Total 31-12-2026",
        "Total 2026",
        "Total FY27",
        "Grand total FY 2026-27",
        "Total Q3",
        "Total Q3 FY27",
        "Subtotal 1st quarter",
        "Sub-total Dec 2026",
        "Total for the month",
        "Total for week ending 5 Dec",
        "Total YTD",
        "Total (12 orders)",
        "Total: 12 orders",
        "Total orders: 12",
        "Total Dec 2026 (1,250 customers)",
    ],
)
def test_a_period_or_a_count_is_a_total_with_or_without_a_date(label: str, date: str) -> None:
    """Counted as data, a month's own total would add the month twice."""
    row = [label, date, "300"]
    assert _read(ACME, row, BETA) == ([3], ["Acme", "Beta"], Decimal(300), {})
    assert _read(ACME, BETA, row) == ([4], ["Acme", "Beta"], Decimal(300), {})


@pytest.mark.parametrize(
    "name",
    [
        "Total Marketing",
        "Total Decor",
        "Total 360 Solutions",
        "Total Environment (2 sites)",
        "Sub-Total Logistics",
    ],
)
def test_a_name_that_only_starts_like_a_period_or_a_count_is_data(name: str) -> None:
    row = [name, "2026-12-02", "5000"]
    assert _read(ACME, row, BETA) == ([], ["Acme", name, "Beta"], Decimal(5300), {})
    assert _read(ACME, BETA, row) == ([], ["Acme", "Beta", name], Decimal(5300), {})


@pytest.mark.parametrize("label", ["Total North", "Total Environment Pvt Ltd"])
def test_any_other_label_without_its_own_date_is_a_total(label: str) -> None:
    row = [label, "", "300"]
    assert _read(ACME, row, BETA) == ([3], ["Acme", "Beta"], Decimal(300), {})
    assert _read(ACME, BETA, row) == ([4], ["Acme", "Beta"], Decimal(300), {})
