# SPDX-License-Identifier: Apache-2.0
"""A Google Sheets scan keeps no value from a personal column: not in the 10c check grid, a
column's total, its count of different values, or the newest date; not for a tab awaiting its
check, one left out, or one whose header row is wrong. Every name and number here is made up,
and the whole metadata database is searched for them after each scan."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest
import sqlalchemy as sa

from othor.connectors import service
from othor.connectors.models import SheetTab, SourceColumn, SourceTable
from othor.connectors.sheets.detect import detect, tab_use
from othor.connectors.sheets.personal import hide
from othor.connectors.sheets.read import duckdb_table, read_tabs
from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from othor.jobs.runner import WorkerContext, run_pending
from othor.setup import tab_fix
from othor.web.sources_view import check_view

NOW = dt.datetime(2026, 11, 30, 6, 0, tzinfo=dt.UTC)
FILE = "visits-book"
OWNER = "owner-1"
HEAD = ["Visit date", "Branch", "Phone", "Salary (₹ L)", "Order value (₹ L)", "Orders", "City"]
PHONES = ["9000011111", "9000022222", "9000033333", "9000044444", "9000055555", "9000066666"]
# four figures before the point, so no time of day holds one
PAY = ["7031.07", "8032.07", "9033.07", "6034.07", "5035.07", "4036.07"]
# and what they add up to
SECRETS = [*PHONES, *PAY, "54000233331", "39201.42", "3920142000"]


def visits() -> list[list[str]]:
    out = [["Visits FY27", "", "", "", "", "", ""], HEAD]
    for i in range(6):
        out.append(
            [
                f"{i + 1:02}-11-2026",
                "South" if i % 2 else "West",
                PHONES[i],
                PAY[i],
                "10",
                "3",
                "Pune",
            ]
        )
    return [*out, ["Total", "", "", "39201.42", "60", "18", ""]]


def sheet(values: list[list[str]], title: str = "Visits") -> dict[str, Any]:
    return {"properties": {"title": title, "sheetId": 1}, "values": values, "merges": []}


@pytest.fixture
def world(session_factory, two_companies, tmp_path, db_url):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")  # type: ignore[call-arg]
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    ctx = WorkerContext(settings, session_factory, key, clock=lambda: NOW)
    folder = settings.sample_dir / "sheets"
    folder.mkdir(parents=True)
    (folder / "auth.json").write_text(json.dumps({"account": "owner@acme.example"}))
    state: dict[str, uuid.UUID] = {}

    def scan(*sheets: dict[str, Any], tabs: dict[str, Any] | None = None) -> dict[str, SheetTab]:
        doc = {"spreadsheetId": FILE, "properties": {"title": "Book"}, "sheets": list(sheets)}
        (folder / f"{FILE}.json").write_text(json.dumps(doc))
        with session_factory() as s, tenant_scope(cid):
            if "sid" not in state:
                src = service.create_sheets_source(
                    s, key, cid, files=[{"id": FILE}], secret={"fixture": True},
                    account="owner@acme.example", actor=OWNER, in_setup=True,
                )  # fmt: skip
                state["sid"] = src.id
            else:
                src = s.get(service.Source, state["sid"])
            service.start_scan(s, src, actor=OWNER, tabs=tabs)
            s.commit()
        run_pending(ctx)
        with session_factory() as s, tenant_scope(cid):
            got = {t.tab_name: t for t in s.scalars(sa.select(SheetTab))}
            s.expunge_all()
        return got

    def stored() -> str:
        """Every cell of every table, as text."""
        with session_factory() as s:
            names = sa.inspect(s.get_bind()).get_table_names()
            return "\n".join(
                str(tuple(r)) for n in names for r in s.execute(sa.text(f'SELECT * FROM "{n}"'))
            )

    return SimpleNamespace(
        scan=scan, stored=stored, cid=cid, sf=session_factory, ctx=ctx, state=state, key=key
    )


def test_a_tab_to_check_keeps_no_personal_value(world):
    tab = world.scan(sheet(visits()))["Visits"]
    assert tab.status == "unchecked" and tab.shape["preview"]["rows"]
    kept = world.stored()
    assert not [x for x in SECRETS if x in kept]
    # only the business column has a total
    assert tab.shape["totals"] == {"Order value (₹ L)": "6000000", "Orders": "18"}
    assert {c["header"] for c in tab.shape["columns"] if c["personal"]} == {
        "Phone",
        "Salary (₹ L)",
    }


def test_the_check_grid_still_reads_well(world):
    tab = world.scan(sheet(visits()))["Visits"]
    v = check_view(tab)
    rows = {r["n"]: r for r in v.grid}
    assert rows[1]["cells"][0]["v"] == "Visits FY27"
    assert [c["v"] for c in rows[2]["cells"]] == HEAD  # the headers all stay
    first = rows[3]["cells"]
    assert [c["v"] for c in first] == ["01-11-2026", "West", "", "", "10", "3", "Pune"]
    assert [c["cls"] for c in first][2:4] == ["blank", "blank"]
    assert "blank" not in rows[2]["cells"][2]["cls"]
    assert rows[9]["cls"] == "out" and rows[9]["cells"][0]["v"] == "Total"
    read = [(k, val) for k, val, _sub in v.read]
    assert ("Phone", "Personal data, left out") in read
    assert ("Salary (₹ L)", "Personal data, left out") in read
    assert not any(k == "Salary (₹ L)" and "Read as" in val for k, val in read)
    assert ("Order value (₹ L)", "Read as ₹ lakh") in read
    assert tab_fix.number_columns(tab) == ["Order value (₹ L)", "Orders"]


@pytest.mark.parametrize("row", [1, 2, 3, 4, 5])
def test_moving_the_header_row_never_brings_a_value_back(world, row):
    tid = str(world.scan(sheet(visits()))["Visits"].id)
    tab = world.scan(sheet(visits()), tabs={tid: {"header_row": row}})["Visits"]
    assert tab.header_row == row and tab.shape["preview"]["rows"]
    kept = world.stored()  # column names and the scan's statistics too
    assert not [x for x in SECRETS if x in kept]
    # and moved back, the tab reads as before
    tab = world.scan(sheet(visits()), tabs={tid: {"header_row": 2}})["Visits"]
    assert [c["header"] for c in tab.shape["columns"]] == HEAD


def test_a_band_over_the_header_is_not_a_header():
    values = [
        ["", "", "Address", "", ""],
        ["Order date", "Order no", "City", "State", "Value"],
        ["01-11-2026", "A1", "Pune", "MH", "10"],
        ["02-11-2026", "A2", "Mysuru", "KA", "20"],
    ]
    s = detect(sheet(values), today=NOW.date())
    kept, header_is_data = hide(sheet(values), s, {h for h, _ in tab_use(s).personal})
    assert kept["values"] == values and not header_is_data


def test_total_in_a_personal_column_still_marks_its_row():
    values = [
        ["Contact name", "Branch", "Orders"],
        ["Made Up", "Pune", "10"],
        ["Total for Made Up", "", "10"],
    ]
    s = detect(sheet(values), today=NOW.date())
    kept, _ = hide(sheet(values), s, {"Contact name"})
    assert [r[0] for r in kept["values"]] == ["Contact name", "", "Total"]


def test_a_date_of_birth_is_never_the_newest_date(world):
    values = [
        ["Branch", "Date of birth", "Joined", "Orders", "City", "Region"],
        ["West", "21-12-1987", "01-10-2026", "3", "Pune", "W"],
        ["South", "17-08-1991", "04-10-2026", "4", "Kochi", "S"],
    ]
    tab = world.scan(sheet(values))["Visits"]
    assert tab.shape["newest_date"] == "2026-10-04"
    values = [[r[0], r[1], *r[3:]] for r in values]
    tab = world.scan(sheet(values))["Visits"]
    assert tab.shape["newest_date"] is None
    kept = world.stored()
    assert not [
        x for x in ("1987-", "-1987", "1991-", "-1991", "Dec 1987", "Aug 1991") if x in kept
    ]


def test_left_out_and_ignored_tabs_keep_nothing(world):
    staff = [["Employee name", "Phone", "Salary"], ["Made Up", PHONES[0], PAY[0]]]
    pivot = [["Branch", "Phone", "Orders"], ["West", PHONES[1], "3"], ["South", PHONES[2], "3"]]
    tabs = world.scan(sheet(staff, "Staff"), sheet(pivot, "Summary"))
    assert "preview" not in tabs["Staff"].shape and "totals" not in tabs["Staff"].shape
    kept = world.stored()
    assert not [x for x in ("Made Up", *PHONES, *PAY) if x in kept]
    with world.sf() as s, tenant_scope(world.cid):
        cols = {
            c.name: c
            for c in s.scalars(
                sa.select(SourceColumn)
                .join(SourceTable, SourceTable.id == SourceColumn.table_id)
                .where(SourceTable.name == "Summary")
            )
        }
    assert cols["Phone"].is_personal and "distinct" not in (cols["Phone"].stats or {})


def test_the_night_leaves_out_a_personal_column_with_a_very_long_header(world):
    long = "x" * 210 + " phone"
    values = [
        ["Visit date", long, "Orders", "Branch"],
        ["01-11-2026", PHONES[0], "3", "West"],
        ["02-11-2026", PHONES[1], "4", "South"],
    ]
    tab = world.scan(sheet(values))["Visits"]
    assert tab.status == "confirmed" and tab.selected
    with tenant_scope(world.cid):
        assert read_tabs(
            world.ctx.settings, world.sf, world.key, world.state["sid"], lambda: NOW
        ).ok
    con = duckdb.connect(str(world.ctx.settings.analytics_path(world.cid)), read_only=True)
    got = [r[0] for r in con.execute(f'DESCRIBE "{duckdb_table(tab)}"').fetchall()]
    assert got == ["visit_date", "orders", "branch"]
