# SPDX-License-Identifier: Apache-2.0
"""A negative in brackets, as Sheets and Excel's accounting and currency formats write it:
"₹(500)" was read as +500 and "($500)" as an empty cell. Read through detect and extract, the way
a tab is."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from othor.connectors.sheets.detect import detect, parse_number
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 15)


@pytest.mark.parametrize(
    ("cell", "value"),
    [
        ("(500)", -500),
        ("(-500)", -500),
        ("(₹-1,250.50)", -1250.50),
        ("₹(500)", -500),
        ("$ (1,000.12)", -1000.12),
        ("($1,000.12)", -1000.12),
        ("(₹5,00,000)", -500000),
        ("(5%)", -5),
        ("-$500", -500),
        ("−₹1,200.50", -1200.5),
        ("₹ 500", 500),
        ("1,23,456", 123456),
        ("₹1250.50", 1250.5),
        ("(₹1250.50)", -1250.5),
        ("₹(1250.50)", -1250.5),
        ("−$1250", -1250),
        ("€ 1234567.89", 1234567.89),
        ("₹12,34,567.89", 1234567.89),
        ("($1,234,567.89)", -1234567.89),
        ("-(500)", -500),
        ("-(1,250)", -1250),
        ("−(1,250)", -1250),
        ("-(₹1,250)", -1250),
        ("-₹(500)", -500),
        ("Rs. 1,250.50", 1250.5),
        ("Rs.1,250.50", 1250.5),
        ("Rs 500", 500),
        ("rs. 1,00,000", 100000),
        ("INR 1,250.50", 1250.5),
        ("inr 500", 500),
        ("-Rs. 500", -500),
        ("−INR 1,200.50", -1200.5),
        ("(Rs. 500)", -500),
        ("(INR 1,250.50)", -1250.5),
        ("Rs.(500)", -500),
        ("INR (500)", -500),
        ("-(Rs. 1,250)", -1250),
        ("-Rs. (500)", -500),
        ("(-Rs. 500)", -500),
    ],
)
def test_a_number_keeps_its_sign(cell: str, value: float) -> None:
    assert parse_number(cell) == value


@pytest.mark.parametrize("cell", ["(see note)", "()", "₹($500)", "(FY26)"])
def test_other_words_in_brackets_are_not_numbers(cell: str) -> None:
    assert parse_number(cell) is None


@pytest.mark.parametrize(
    "cell",
    [
        "₹1250,000",
        "₹1,,250",
        "$1250.5.0",
        "(₹1250",
        "$5)",
        "-(500",
        "-500)",
        "-(-500)",
        "€1250x",
        "Rs.",
        "INR",
        "Rs.($500)",
        "$(INR 500)",
        "RS-500",
        "RS500",
        "INR500",
        "Rs. 1250x",
        "-(-Rs. 500)",
        "Rs. pending",
        "INR pending",
        "(Rs. pending)",
        "Rs. N/A",
    ],
)
def test_malformed_currency_is_not_a_number(cell: str) -> None:
    assert parse_number(cell) is None


@pytest.mark.parametrize(
    ("cell", "total"),
    [
        ("₹1,250.50", "1650.50"),
        ("₹1250.50", "1650.50"),
        ("(₹1,250.50)", "-850.50"),
        ("(₹1250.50)", "-850.50"),
    ],
)
def test_grouping_does_not_change_the_invoice_total(cell: str, total: str) -> None:
    sheet = {
        "properties": {"title": "Invoices"},
        "values": [["Invoice", "Amount (₹)"]]
        + [[f"INV-{i}", "100.00"] for i in range(1, 5)]
        + [["INV-5", cell]],
    }
    df, unread = extract_counted(sheet, detect(sheet, today=TODAY), today=TODAY)
    assert unread == {}
    assert df["amount"].count() == 5
    assert sum(df["amount"]) == Decimal(total)


@pytest.mark.parametrize("refund", ["$ (250.50)", "($250.50)", "(250.50)", "-$250.50"])
def test_a_refund_is_taken_off_the_total(refund: str) -> None:
    sheet = {
        "properties": {"title": "Orders"},
        "values": [["Order date", "Region", "Amount ($)"]]
        + [[f"2026-11-{d:02d}", "West", "$1,000.00"] for d in range(1, 6)]
        + [["2026-11-06", "West", refund]],
    }
    df, unread = extract_counted(sheet, detect(sheet, today=TODAY), today=TODAY)
    assert unread == {}
    assert sum(df["amount"]) == Decimal("4749.50")


@pytest.mark.parametrize(
    ("cell", "total"),
    [
        ("Rs. 1,250.50", "1650.50"),
        ("INR 1,250.50", "1650.50"),
        ("(Rs. 250.50)", "149.50"),
        ("INR (250.50)", "149.50"),
    ],
)
def test_rs_and_inr_cells_in_numeric_column_are_read(cell: str, total: str) -> None:
    sheet = {
        "properties": {"title": "Invoices"},
        "values": [["Invoice", "Amount"]]
        + [[f"INV-{i}", "₹100.00"] for i in range(1, 5)]
        + [["INV-5", cell]],
    }
    shape = detect(sheet, today=TODAY)
    assert {c.header: c.kind for c in shape.columns}["Amount"] == "number"
    df, unread = extract_counted(sheet, shape, today=TODAY)
    assert unread == {}
    assert df["amount"].count() == 5
    assert sum(df["amount"]) == Decimal(total)
