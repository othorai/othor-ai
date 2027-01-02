# SPDX-License-Identifier: Apache-2.0
"""The sheet catalogue counts the same data rows that extraction reads."""

import datetime as dt

import pytest

from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 27)
A = ["Acme", "2026-12-01", "100"]
B = ["Beta", "2026-12-02", "200"]
SUBTOTAL = ["Subtotal", "", "100"]


@pytest.mark.parametrize(
    ("rows", "expected_range", "total_rows"),
    [
        ([A, B], "A2:C3", []),
        ([A, SUBTOTAL, B], "A2:C4", [3]),
        ([SUBTOTAL, A, B], "A3:C4", [2]),
        ([A, B, SUBTOTAL], "A2:C3", [4]),
        ([SUBTOTAL, A, SUBTOTAL, SUBTOTAL, B, SUBTOTAL], "A3:C6", [2, 4, 5, 7]),
    ],
)
def test_row_count_excludes_subtotals(rows, expected_range, total_rows):
    sheet = {
        "properties": {"title": "Invoices"},
        "values": [["Customer", "Date", "Amount"], *rows],
    }
    shape = detect(sheet, today=TODAY)
    frame, unread = extract_counted(sheet, shape, today=TODAY)

    assert shape.range_a1 == expected_range
    assert shape.total_rows == total_rows
    assert len(frame) == 2
    assert unread == {}
    assert shape.row_count == len(frame)


def test_row_count_when_no_data_rows_remain():
    sheet = {
        "properties": {"title": "Invoices"},
        "values": [["Customer", "Date", "Amount"], SUBTOTAL],
    }
    shape = detect(sheet, today=TODAY)
    assert shape.row_count == 0
