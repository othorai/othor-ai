# SPDX-License-Identifier: Apache-2.0
"""An uploaded Excel or CSV file leaves out what a Google Sheets tab leaves out (24 Dec 2026)."""

from __future__ import annotations

import datetime as dt

import pytest

from othor.connectors.classify import blank_personal
from othor.connectors.sheets.detect import detect, tab_use
from othor.setup import parse

ROWS = [[f"Asha {i}", "Punjab", str(i)] for i in range(1, 6)]


def test_a_bare_name_is_personal_in_a_tab_about_people() -> None:
    grid = [["Name", "Region", "Days"], *ROWS]
    out, found = blank_personal(grid, tab="Staff")
    assert found == ("Name",) and "Asha" not in str(out)
    assert blank_personal(grid, tab="Customers") == (grid, ())


def test_a_header_far_down_is_found() -> None:
    notes = [["Weekly sheet"], *[[f"note {i}"] for i in range(24)]]
    out, found = blank_personal([*notes, ["Employee name", "Region", "Days"], *ROWS], tab="Week")
    assert found == ("Employee name",) and "Asha" not in str(out)


def test_a_lone_note_far_down_is_not_a_header() -> None:
    grid = [["Item", "Region", "Days"], *[["Yarn", "Punjab", "1"]] * 20, ["Address", "", ""]]
    grid += [["Cloth", "Punjab", "2"]]
    assert blank_personal(grid, tab="Items") == (grid, ())


def test_the_word_total_is_kept_and_nothing_after_it() -> None:
    grid = [["Employee name", "Contact name", "Days"], ["Total Asha", "Ravi", "9"]]
    out, _found = blank_personal(grid, tab="Week")
    assert out[1] == ["Total", "", "9"]


@pytest.mark.parametrize("tab", ["Staff", "Customers", "OCPR", "Week 12", "HR", "Staff list"])
@pytest.mark.parametrize(
    "header",
    [
        ["Name", "Region", "Days"],
        ["Name", "Phone", "Days"],
        ["Salary (₹ L)", "Region", "Days"],
        ["CntctCode", "CardCode", "FirstName"],
        ["Customer", "Contact email", "Days"],
    ],
)
def test_never_looser_than_a_google_sheets_tab(tab: str, header: list[str]) -> None:
    grid = [header, *ROWS]
    shape = detect({"properties": {"title": tab}, "values": grid}, today=dt.date(2026, 12, 24))
    in_sheets = {c for c, _kind in tab_use(shape).personal}
    assert in_sheets <= set(blank_personal(grid, tab=tab)[1])


def test_camel_case_headers_and_tab_names_are_left_out() -> None:
    grid = [["name", "customerEmail", "Days"], ["Asha", "a@x.example", "4"]]
    out, found = blank_personal(grid, tab="StaffList")
    assert set(found) == {"name", "customerEmail"} and out[1] == ["", "", "4"]


def test_an_uploaded_staff_list_keeps_no_name() -> None:
    raw = "Name,Region,Days\n" + "\n".join(",".join(r) for r in ROWS)
    got = parse.parse_csv(raw.encode(), "staff.csv")
    assert "Name" not in [r.text for r in got.refs] and "Asha" not in str(got.refs)
