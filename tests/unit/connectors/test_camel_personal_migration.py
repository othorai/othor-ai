# SPDX-License-Identifier: Apache-2.0
"""Migration 0060: personal columns named in camelCase that earlier scans kept are flagged and
their statistics cleared, and a Google source names the person of its last sign-in. Made up."""

from __future__ import annotations

import copy
import datetime as dt
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.classify import personal_kind
from othor.connectors.models import SheetTab, Source, SourceColumn, SourceTable
from othor.core.db import make_engine, make_session_factory
from othor.core.events import record_event
from othor.core.tenancy import tenant_scope
from othor.migrations.runner import downgrade, upgrade

BEFORE = "0059_sheet_personal"
TABLES = {
    "orders": ["orderId", "customerEmail", "phoneNumber", "orderValue", "customerName", "phone"],
    "EmployeeDetails": ["Id", "Name", "salaryAmount"],
    "leads": ["name", "emailId", "city"],
    "customers": ["name", "city", "iPhone units"],
}
FOUND = {
    "orders": {"customerEmail": "email", "phoneNumber": "phone", "phone": "phone"},
    "EmployeeDetails": {"Name": "name", "salaryAmount": "salary"},
    "leads": {"name": "name", "emailId": "email"},
    "customers": {},
}
SHAPE: dict[str, Any] = {
    "kind": "table",
    "newest_date": "1991-08-17",
    "yearless": None,
    "columns": [
        {"header": "dateOfBirth", "kind": "date", "distinct": 3},
        {"header": "phoneNumber", "kind": "number", "distinct": 3},
        {"header": "Value", "kind": "number", "distinct": 3},
    ],
    "totals": {"phoneNumber": "18000033333", "Value": "30"},
    "preview": {"total_rows": 1, "rows": [[2, ["17-08-1991", "9000011111", "10"]]]},
}


@pytest.fixture
def moved(db_url, two_companies):
    cid, _other = two_companies
    downgrade(db_url, BEFORE)
    eng = make_engine(db_url)
    sf = make_session_factory(eng)
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    with sf() as s, tenant_scope(cid):
        db = Source(kind="postgres", name="ERP", status="connected", config={}, connected_by=first)
        book = Source(kind="gsheets", name="B", status="connected", config={}, connected_by=first)
        alone = Source(kind="gsheets", name="A", status="connected", config={}, connected_by=first)
        s.add_all([db, book, alone])
        s.flush()
        for name, cols in TABLES.items():
            t = SourceTable(
                source_id=db.id, schema="dbo", name=name, kind="table", stable_key=name,
                personal_count=1 if "phone" in cols else 0,
            )  # fmt: skip
            s.add(t)
            s.flush()
            for i, c in enumerate(cols):
                old = c == "phone"  # what the scan of the time already found
                s.add(
                    SourceColumn(
                        table_id=t.id, position=i, name=c, data_type="text", kind="text",
                        is_personal=old, personal_kind="phone" if old else None,
                        stats=None if old else {"distinct": 4},
                    )
                )  # fmt: skip
        t = SourceTable(
            source_id=book.id, schema="B", name="Week", kind="tab", stable_key="w",
            newest_date=dt.date(1991, 8, 17),
        )  # fmt: skip
        s.add(t)
        s.flush()
        for i, c in enumerate(["dateOfBirth", "phoneNumber", "Value"]):
            s.add(SourceColumn(table_id=t.id, position=i, name=c, data_type="text", kind="text"))
        s.add(
            SheetTab(
                source_id=book.id, table_id=t.id, spreadsheet_id="f", spreadsheet_title="B",
                tab_name="Week", shape=copy.deepcopy(SHAPE),
            )
        )  # fmt: skip
        for who in (first, second):
            record_event(
                s, actor=who, action="source.reconnected", object_type="source", object_id=book.id
            )
            s.flush()
        s.commit()
    upgrade(db_url)

    def rows(q: Any) -> list[Any]:
        with eng.connect() as c:
            return list(c.execute(q))

    yield SimpleNamespace(rows=rows, url=db_url, first=first, second=second)
    eng.dispose()


def _columns(moved: Any) -> list[Any]:
    q = sa.select(
        SourceTable.name, SourceColumn.name, SourceColumn.personal_kind, SourceColumn.is_personal,
        SourceColumn.stats, SourceTable.personal_count,
    ).join(SourceTable, SourceTable.id == SourceColumn.table_id)  # fmt: skip
    return moved.rows(q)


def test_camel_case_columns_are_flagged_and_their_statistics_cleared(moved):
    got = _columns(moved)
    for table, want in FOUND.items():
        cols = [r for r in got if r[0] == table]
        assert {r[1]: r[2] for r in cols if r[3]} == want, table
        assert all(r[4] is None for r in cols if r[3]), table
        assert all(r[4] == {"distinct": 4} for r in cols if not r[3]), table
        assert {r[5] for r in cols} == {len(want)}, table


def test_the_frozen_rules_agree_with_the_scans(moved):
    for table, name, kind, _p, _s, _n in _columns(moved):
        people = table in ("EmployeeDetails", "leads")
        assert personal_kind(name, people_table=people) == kind, (table, name)


def test_a_tabs_kept_values_are_cleared(moved):
    (shape,) = [r[0] for r in moved.rows(sa.select(SheetTab.shape))]
    assert shape["totals"] == {"Value": "30"} and "preview" not in shape
    assert shape["newest_date"] is None
    assert [(c["distinct"], c.get("personal", False)) for c in shape["columns"]] == [
        (0, True),
        (0, True),
        (3, False),
    ]
    q = sa.select(SourceTable.newest_date).where(SourceTable.name == "Week")
    assert moved.rows(q)[0][0] is None


def test_a_google_source_names_the_person_of_its_last_sign_in(moved):
    got = dict(moved.rows(sa.select(Source.name, Source.connected_by)))
    assert got == {"ERP": moved.first, "A": moved.first, "B": moved.second}


def test_running_it_again_changes_nothing(moved):
    before = _columns(moved), moved.rows(sa.select(SheetTab.shape))
    downgrade(moved.url, BEFORE)
    upgrade(moved.url)
    assert (_columns(moved), moved.rows(sa.select(SheetTab.shape))) == before
