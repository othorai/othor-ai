# SPDX-License-Identifier: Apache-2.0
"""Migration 0062: personal columns under names the earlier rules missed are flagged in what
earlier scans kept, and their statistics cleared. Made up."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.classify import personal_kind
from othor.connectors.models import SheetTab, Source, SourceColumn, SourceTable
from othor.core.db import make_engine, make_session_factory
from othor.core.tenancy import tenant_scope
from othor.migrations.runner import downgrade, upgrade

BEFORE = "0061_code_browser"
WANT: dict[str, str | None] = {
    "email": "email",  # found by the scan of the time
    "contact_number": "phone",
    "cellPhone": "phone",
    "cellphone": "phone",
    "pan_card_number": "pan",
    "aadhaar_card_no": "aadhaar",
    "birthdate": "dob",
    "salary_monthly": "salary",
    "Salary monthly (₹ L)": "salary",
    "passportNumber": "passport",
    "driving_licence_no": "id_card",
    "credit_card_number": "payment_card",
    "password_hash": "password",
    "acc_no": "bank_account",
    "contact_person": "name",
    "job_card_no": None,
    "credit_card_sales": None,
    "region": None,
}
SHAPE: dict[str, Any] = {
    "kind": "table",
    "columns": [
        {"header": "contact_number", "kind": "number", "distinct": 3},
        {"header": "Value", "kind": "number", "distinct": 3},
    ],
    "totals": {"contact_number": "18000033333", "Value": "30"},
    "preview": {"total_rows": 1, "rows": [[2, ["9000011111", "10"]]]},
}


@pytest.fixture
def moved(db_url, two_companies):
    cid, _other = two_companies
    downgrade(db_url, BEFORE)
    eng = make_engine(db_url)
    sf = make_session_factory(eng)
    with sf() as s, tenant_scope(cid):
        db = Source(kind="postgres", name="ERP", status="connected", config={})
        book = Source(kind="gsheets", name="B", status="connected", config={})
        s.add_all([db, book])
        s.flush()
        t = SourceTable(
            source_id=db.id, schema="dbo", name="orders", kind="table", stable_key="o",
            personal_count=1,
        )  # fmt: skip
        tab = SourceTable(source_id=book.id, schema="B", name="Week", kind="tab", stable_key="w")
        s.add_all([t, tab])
        s.flush()
        for i, name in enumerate(WANT):
            old = name == "email"
            s.add(
                SourceColumn(
                    table_id=t.id, position=i, name=name, data_type="text", kind="text",
                    is_personal=old, personal_kind="email" if old else None,
                    stats=None if old else {"distinct": 4},
                )
            )  # fmt: skip
        for i, name in enumerate(["contact_number", "Value"]):
            s.add(
                SourceColumn(table_id=tab.id, position=i, name=name, data_type="text", kind="text")
            )
        s.add(
            SheetTab(
                source_id=book.id, table_id=tab.id, spreadsheet_id="f", spreadsheet_title="B",
                tab_name="Week", shape=copy.deepcopy(SHAPE),
            )
        )  # fmt: skip
        s.commit()
    upgrade(db_url)

    def rows(q: Any) -> list[Any]:
        with eng.connect() as c:
            return list(c.execute(q))

    yield SimpleNamespace(rows=rows, url=db_url)
    eng.dispose()


def _orders(moved: Any) -> list[Any]:
    q = sa.select(
        SourceColumn.name, SourceColumn.personal_kind, SourceColumn.is_personal,
        SourceColumn.stats, SourceTable.personal_count,
    ).join(SourceTable, SourceTable.id == SourceColumn.table_id).where(
        SourceTable.name == "orders"
    )  # fmt: skip
    return moved.rows(q)


def test_missed_columns_are_flagged_and_their_statistics_cleared(moved):
    got = _orders(moved)
    assert {r[0]: r[1] for r in got} == WANT
    for name, kind, personal, stats, count in got:
        assert personal == (kind is not None), name
        assert stats == (None if personal else {"distinct": 4}), name
        assert count == sum(1 for k in WANT.values() if k)


def test_the_frozen_rules_agree_with_the_scans(moved):
    for name, kind, *_ in _orders(moved):
        assert personal_kind(name, people_table=False) == kind, name


def test_a_tabs_kept_values_are_cleared(moved):
    ((shape,),) = moved.rows(sa.select(SheetTab.shape))
    assert shape["totals"] == {"Value": "30"} and "preview" not in shape
    assert [c["distinct"] for c in shape["columns"]] == [0, 3]


def test_running_it_again_changes_nothing(moved):
    before = _orders(moved)
    downgrade(moved.url, BEFORE)
    upgrade(moved.url)
    assert _orders(moved) == before
