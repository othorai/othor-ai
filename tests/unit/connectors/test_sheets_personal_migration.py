# SPDX-License-Identifier: Apache-2.0
"""Migration 0059: what earlier Google Sheets scans kept of personal columns is cleared, on
SQLite and PostgreSQL, and the rest of each tab's shape is left as it was. Values are made up."""

from __future__ import annotations

import copy
import datetime as dt
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.models import SheetTab, Source, SourceColumn, SourceTable
from othor.core.db import make_engine, make_session_factory
from othor.core.tenancy import tenant_scope
from othor.migrations.runner import downgrade, upgrade
from othor.web.sources_view import check_view

SECRETS = ("9000011111", "9000022222", "7031.07", "8032.07", "18000033333", "Made Up")


def col(letter: str, header: str, kind: str, distinct: int = 2, unit: str | None = None) -> dict:
    return {
        "letter": letter,
        "header": header,
        "kind": kind,
        "unit": unit,
        "date_formats": ["dd-mm-yyyy"] if kind == "date" else [],
        "distinct": distinct,
    }


VISITS: dict[str, Any] = {
    "kind": "table",
    "header_row": 2,
    "first_row": 3,
    "last_row": 4,
    "title_rows": [1],
    "total_rows": [5],
    "newest_date": "2026-11-02",
    "yearless": None,
    "columns": [
        col("A", "Visit date", "date"),
        col("B", "Phone", "number"),
        col("C", "Salary (₹ L)", "number", unit="lakh"),  # not flagged by the scans of the time
        col("D", "Value (₹ L)", "number", unit="lakh"),
        col("E", "TELF1", "number"),  # flagged by the scan, by a rule the migration doesn't hold
    ],
    "totals": {
        "Phone": "18000033333",
        "Salary (₹ L)": "1506314000",
        "Value (₹ L)": "3000000",
        "TELF1": "18000033333",
    },
    "preview": {
        "total_rows": 5,
        "rows": [
            [1, ["Visits FY27", "", "", "", ""]],
            [2, ["Visit date", "Phone", "Salary (₹ L)", "Value (₹ L)", "TELF1"]],
            [3, ["01-11-2026", "9000011111", "7031.07", "10", "9000011111"]],
            [4, ["02-11-2026", "9000022222", "8032.07", "20"]],  # a short row
            [5, ["Total", "", "15063.14", "30", ""]],
        ],
    },
}
# the header set one row too low in 10c: a person's row read as the names
WRONG: dict[str, Any] = {
    "kind": "table",
    "header_row": 2,
    "columns": [col("A", "West", "text"), col("B", "Pune", "text")],
    "totals": {"West": "18000033333"},
    "preview": {
        "total_rows": 3,
        "rows": [
            [1, ["Contact name", "Phone"]],
            [2, ["West", "Pune"]],
            [3, ["Made Up", "9000022222"]],
        ],
    },
}
BORN: dict[str, Any] = {
    "kind": "stale",
    "header_row": 1,
    "newest_date": "1991-08-17",
    "yearless": None,
    "columns": [col("A", "Date of birth", "date"), col("B", "Branch", "text")],
}
PLAIN: dict[str, Any] = {
    "kind": "table",
    "header_row": 1,
    "newest_date": "2026-11-02",
    "columns": [col("A", "Order date", "date"), col("B", "Value", "number")],
    "totals": {"Value": "30"},
    "preview": {"total_rows": 2, "rows": [[1, ["Order date", "Value"]], [2, ["02-11-2026", "30"]]]},
}


@pytest.fixture
def cleared(db_url, two_companies):
    """Tabs as earlier scans stored them, on a database one migration back; then upgraded."""
    cid, other = two_companies
    downgrade(db_url, "0058_billing_seats")
    eng = make_engine(db_url)
    sf = make_session_factory(eng)
    ids: dict[str, uuid.UUID] = {}
    tables: dict[str, uuid.UUID] = {}

    def add(company: uuid.UUID, tabs: dict[str, Any], flagged: dict[str, list[str]]) -> None:
        with sf() as s, tenant_scope(company):
            src = Source(kind="gsheets", name="Book", status="connected", config={})
            s.add(src)
            s.flush()
            for name, shape in tabs.items():
                newest = (shape or {}).get("newest_date")
                t = SourceTable(
                    source_id=src.id, schema="Book", name=name, kind="tab", stable_key=name,
                    newest_date=dt.date.fromisoformat(newest) if newest else None,
                )  # fmt: skip
                s.add(t)
                s.flush()
                for i, h in enumerate(flagged.get(name, [])):
                    s.add(
                        SourceColumn(
                            table_id=t.id, position=i, name=h, data_type="text", kind="text",
                            is_personal=True, personal_kind="phone",
                        )
                    )  # fmt: skip
                x = SheetTab(
                    source_id=src.id, table_id=t.id, spreadsheet_id="f", spreadsheet_title="Book",
                    tab_name=name, shape=copy.deepcopy(shape),
                )  # fmt: skip
                s.add(x)
                s.flush()
                ids[name], tables[name] = x.id, t.id
            s.commit()

    add(
        cid,
        {"Visits": VISITS, "Wrong": WRONG, "Born": BORN, "Plain": PLAIN, "None": None},
        {"Visits": ["Phone", "TELF1"], "Born": ["Date of birth"]},
    )
    add(other, {"Theirs": VISITS}, {"Theirs": ["TELF1"]})  # every company's, not one's
    upgrade(db_url)

    def shapes() -> dict[str, Any]:
        with eng.connect() as c:
            q = sa.select(SheetTab.tab_name, SheetTab.shape)
            return {n: sh for n, sh in c.execute(q)}

    def newest(name: str) -> Any:
        with eng.connect() as c:
            q = sa.select(SourceTable.newest_date).where(SourceTable.name == name)
            return c.execute(q).scalar_one()

    yield SimpleNamespace(shapes=shapes, newest=newest, url=db_url)
    eng.dispose()


def test_personal_values_are_cleared_and_the_rest_stays(cleared):
    got = cleared.shapes()
    assert not [x for x in SECRETS if x in str(got)]
    v = got["Visits"]
    assert v["totals"] == {"Value (₹ L)": "3000000"}
    assert [r for _n, r in v["preview"]["rows"]] == [
        ["Visits FY27", "", "", "", ""],
        ["Visit date", "Phone", "Salary (₹ L)", "Value (₹ L)", "TELF1"],
        ["01-11-2026", "", "", "10", ""],
        ["02-11-2026", "", "", "20"],
        ["Total", "", "", "30", ""],
    ]
    assert [(c["distinct"], c.get("personal", False)) for c in v["columns"]] == [
        (2, False),
        (0, True),
        (0, True),
        (2, False),
        (0, True),
    ]
    assert v["newest_date"] == "2026-11-02" and v["header_row"] == 2
    assert "7031.07" not in str(got["Theirs"]) and got["Theirs"]["totals"].get("Phone") is None
    assert got["Plain"] == PLAIN and got["None"] is None


def test_a_tab_whose_header_was_read_wrong_loses_its_rows_and_the_page_copes(cleared):
    w = cleared.shapes()["Wrong"]
    assert "preview" not in w and "totals" not in w and w["columns"] == WRONG["columns"]
    page = check_view(SheetTab(shape=w))
    assert page.grid == [] and len(page.columns) == 2


def test_a_date_of_birth_kept_as_the_newest_date_is_cleared(cleared):
    assert cleared.shapes()["Born"]["newest_date"] is None and cleared.newest("Born") is None
    assert cleared.newest("Visits") == dt.date(2026, 11, 2)


def test_running_it_again_changes_nothing(cleared):
    before = cleared.shapes()
    downgrade(cleared.url, "0058_billing_seats")
    upgrade(cleared.url)
    assert cleared.shapes() == before
