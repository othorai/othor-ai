# SPDX-License-Identifier: Apache-2.0
"""A customer whose name starts with "Total" is data, not a total row (#294).

A plain label ("Total", "Grand total", "Subtotal") is always a total. A longer one ("Total
Environment Pvt Ltd") is data when its row has its own date, and a total when it has none.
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
    "label", ["Total", "TOTAL", "Total:", "Grand total", "Subtotal", "Sub total", " Sub total : "]
)
def test_a_plain_label_is_a_total_with_or_without_a_date(label: str, date: str) -> None:
    row = [label, date, "300"]
    assert _read(ACME, row, BETA) == ([3], ["Acme", "Beta"], Decimal(300), {})
    assert _read(ACME, BETA, row) == ([4], ["Acme", "Beta"], Decimal(300), {})


@pytest.mark.parametrize(
    "label", ["Total North", "Total (12 orders)", "Grand total FY27", "Total Dec 2026"]
)
def test_a_longer_label_without_its_own_date_is_a_total(label: str) -> None:
    """A date inside the label is part of its name, not the row's own date."""
    row = [label, "", "300"]
    assert _read(ACME, row, BETA) == ([3], ["Acme", "Beta"], Decimal(300), {})
    assert _read(ACME, BETA, row) == ([4], ["Acme", "Beta"], Decimal(300), {})
