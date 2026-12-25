# SPDX-License-Identifier: Apache-2.0
"""#295: "FY27" or "FY26-27" in a tab's title names the fiscal year ending in 2027, as a goal's
"FY27" does. A date written without a year takes the calendar year its month falls in there, by
the company's own fiscal year start; a row that carries its own year keeps it."""

from __future__ import annotations

import datetime as dt
import json

import duckdb
import pytest

from othor.connectors.models import SheetTab, Source
from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import extract, extract_counted, header_fingerprint
from othor.connectors.sheets.read import duckdb_table, read_tabs
from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.models import Company
from othor.core.tenancy import tenant_scope

TODAY = dt.date(2027, 2, 20)
HEAD = ["Customer", "Date", "Amount (₹)"]
DATES = ["15 Nov", "20 Dec", "10 Jan", "12 Feb"]
FROM_APRIL = ["2026-11-15", "2026-12-20", "2027-01-10", "2027-02-12"]
FROM_JANUARY = ["2027-11-15", "2027-12-20", "2027-01-10", "2027-02-12"]


def _sheet(title: str, dates: list[str]) -> dict:
    rows = [[f"Customer {i}", d, f"{1000 + i}"] for i, d in enumerate(dates)]
    return {
        "properties": {"title": "Sales", "sheetId": 1},
        "values": [[title, "", ""], HEAD, *rows],
        "merges": [],
    }


def _dates(title: str, dates: list[str], **kw) -> list[str | None]:
    sheet = _sheet(title, dates)
    df = extract(sheet, detect(sheet, today=TODAY), today=TODAY, **kw)
    return [d.isoformat() if d else None for d in df["date"]]


@pytest.mark.parametrize(
    "title",
    [
        "Sales FY27",
        "Sales FY 27",
        "Sales FY26-27",
        "Sales FY26–27",
        "Sales FY26/27",
        "Sales FY26 - 27",
        "Sales FY26-27 Nov onwards",
        "Sales FY27 - 28 Feb",  # a day, not a range
        "FY26-27Q4 sales",
        "Sales FY2027",
        "Sales FY 2026-27",
        "Sales FY2026-2027",
    ],
)
def test_the_title_names_the_year_that_ends_the_fiscal_year(title):
    assert _dates(title, DATES) == FROM_APRIL
    assert _dates(title, DATES, fy_start_month=1) == FROM_JANUARY


def test_the_months_either_side_of_the_start():
    assert _dates("Sales FY27", ["1 Apr", "31 Mar"]) == ["2026-04-01", "2027-03-31"]
    assert _dates("Sales FY27", ["1 Jan", "31 Dec"], fy_start_month=1) == [
        "2027-01-01",
        "2027-12-31",
    ]
    assert _dates("Sales FY27", ["30 Jun", "1 Jul"], fy_start_month=7) == [
        "2027-06-30",
        "2026-07-01",
    ]


@pytest.mark.parametrize("title", ["Sales FY24-27", "Sales FY27-26", "Sales FY26-2030"])
def test_years_that_do_not_follow_each_other_are_not_guessed_at(title):
    """More than one fiscal year: the tab's order gives the years, and the owner is asked."""
    s = detect(_sheet(title, DATES), today=TODAY)
    assert s.yearless == ("Dates", "Nov 2026", "Feb 2027")
    assert _dates(title, DATES) == FROM_APRIL


def test_29_february_is_read_in_a_leap_year_only():
    assert _dates("Sales FY28", ["28 Feb", "29 Feb"]) == ["2028-02-28", "2028-02-29"]
    sheet = _sheet("Sales FY27", ["28 Feb", "29 Feb"])
    df, unread = extract_counted(sheet, detect(sheet, today=TODAY), today=TODAY)
    assert list(df["date"]) == [dt.date(2027, 2, 28), None]  # no such day in 2027
    assert unread == {"Date": 1}


def test_a_row_with_its_own_year_keeps_it():
    sheet = {
        "properties": {"title": "Weekly"},
        "values": [
            ["Sales FY27", "", ""],
            ["Month", "Week", "Amount (₹)"],
            ["Mar 2026", "Mon 16 Mar", "1000"],  # last year's row, kept for comparison
            ["", "Mon 18 Jan", "1100"],
        ],
    }
    df = extract(sheet, detect(sheet, today=TODAY), today=TODAY)
    assert list(df["week"]) == [dt.date(2026, 3, 16), dt.date(2027, 1, 18)]


@pytest.mark.parametrize(("start", "want"), [(4, FROM_APRIL), (1, FROM_JANUARY)])
def test_the_nightly_read_uses_the_companys_fiscal_year_start(
    session_factory, two_companies, tmp_path, db_url, start, want
):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")  # type: ignore[call-arg]
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    sheet = _sheet("Sales FY27", DATES)
    folder = settings.sample_dir / "sheets"
    folder.mkdir(parents=True)
    (folder / "auth.json").write_text(json.dumps({"account": "owner@staples.example"}))
    doc = {"spreadsheetId": "books", "properties": {"title": "Books"}, "sheets": [sheet]}
    (folder / "books.json").write_text(json.dumps(doc))
    shape = detect(sheet, today=TODAY)
    with session_factory() as s, tenant_scope(cid):
        s.get_one(Company, cid).fiscal_year_start_month = start
        src = Source(
            company_id=cid,
            workspace_id=cid,
            kind="gsheets",
            name="Books",
            status="connected",
            config={"files": [{"id": "books", "title": "Books"}]},
        )
        s.add(src)
        s.flush()
        tab = SheetTab(
            company_id=cid,
            workspace_id=cid,
            source_id=src.id,
            spreadsheet_id="books",
            spreadsheet_title="Books",
            tab_name="Sales",
            selected=True,
            status="confirmed",
            confirmed_by="scan",
            header_row=shape.header_row,
            last_row=shape.last_row,
            shape={"columns": [{"header": c.header, "kind": c.kind} for c in shape.columns]},
            header_fingerprint=header_fingerprint(shape),
        )
        s.add(tab)
        s.commit()
        sid, table = src.id, duckdb_table(tab)

    now = dt.datetime(2027, 2, 20, 20, 30, tzinfo=dt.UTC)
    with tenant_scope(cid):
        got = read_tabs(settings, session_factory, key, sid, lambda: now)
    assert got.ok and got.rows == 4 and not got.problems
    con = duckdb.connect(str(settings.analytics_path(cid)), read_only=True)
    try:
        read = con.execute(f'SELECT CAST(date AS DATE) FROM "{table}" ORDER BY customer').fetchall()
    finally:
        con.close()
    assert [d.isoformat() for (d,) in read] == want
