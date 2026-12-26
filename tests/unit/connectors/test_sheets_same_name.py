# SPDX-License-Identifier: Apache-2.0
"""#366: headers that differ only inside brackets, or hold no English letters, each keep their own
column: in the stored tab, the catalogue the compiler reads, the scan's totals and a metric drafted
from an uploaded workbook. Values are made up."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

import othor.all_models  # noqa: F401  every table
from othor.connectors.models import Source, SourceColumn, SourceTable
from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import column_names, extract, load_duckdb
from othor.core.db import make_engine, make_session_factory
from othor.core.models import Base, Company
from othor.core.tenancy import tenant_scope
from othor.jobs.scan_job import _column_totals
from othor.ontology.compiler.build import compile_records
from othor.ontology.compiler.catalog import Catalog, load_catalog

TODAY = dt.date(2026, 11, 30)
HEADERS = ["Date", "Plant", "Sales (Qty)", "Sales (₹)"]
ROWS = [[f"{d:02d}-10-2026", "Surat", str(10 + d), f"{(10 + d) * 1500:,}"] for d in range(1, 29)]
QTY = sum(10 + d for d in range(1, 29))
HINDI = ["तारीख", "शहर", "मात्रा", "राशि"]


def _sheet(headers: list[str], rows: list[list[str]] = ROWS) -> dict[str, Any]:
    return {"properties": {"title": "Sales"}, "values": [headers, *rows], "merges": []}


def _catalog(tmp_path: Path, headers: list[str], personal: tuple[str, ...] = ()) -> Catalog:
    """The real catalogue, from the columns a scan stores for the tab."""
    tmp_path.mkdir(exist_ok=True)
    engine = make_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    Base.metadata.create_all(engine)
    sf = make_session_factory(engine)
    shape = detect(_sheet(headers), today=TODAY)
    with sf() as s:
        company = Company(slug="acme", name="Acme Traders")
        s.add(company)
        s.commit()
        cid = company.id
    with sf() as s, tenant_scope(cid):
        src = Source(company_id=cid, name="Books", kind="gsheets", status="connected")
        s.add(src)
        s.flush()
        t = SourceTable(
            company_id=cid,
            source_id=src.id,
            schema="Books",
            name="Sales",
            kind="tab",
            stable_key="k",
            state="done",
            use="metric_source",
        )
        s.add(t)
        s.flush()
        # stored last first: the names follow the tab's order, not the rows'
        for i, c in reversed(list(enumerate(shape.data_columns))):
            kind = {"date": "date", "number": "decimal"}.get(c.kind, "text")
            s.add(
                SourceColumn(
                    company_id=cid,
                    table_id=t.id,
                    position=i,
                    name=c.header,
                    data_type=c.kind,
                    kind=kind,
                    is_personal=c.header in personal,
                )
            )
            s.flush()
        s.commit()
        return load_catalog(s)


def _month_total(cat: Catalog, tmp_path: Path, headers: list[str], col: str, date: str) -> Decimal:
    """The month's value of a metric that adds up `col`, by the compiled SQL on the stored tab."""
    table = cat.tables[("Books", "Books", "Sales")]
    assert table.duck_table is not None
    path = tmp_path / "a.duckdb"
    sheet = _sheet(headers)
    load_duckdb(path, table.duck_table, extract(sheet, detect(sheet, today=TODAY), today=TODAY))
    metric = {
        "name": "Sales",
        "table": {"source": "Books", "schema": "Books", "table": "Sales"},
        "measure": {"agg": "sum", "expr": {"col": col}},
        "date": date,
        "grain": "month",
        "unit": "inr",
        "kind": "flow",
        "status": "active",
        "breakdowns": [],
    }
    spec = compile_records({("metric", "sales"): metric}, cat, {"currency": "INR"}, 1)
    sql = spec["metrics"]["sales"]["queries"]["month:"]
    con = duckdb.connect(str(path))
    try:
        rows = con.execute(sql, {"from": "2026-10-01", "to": "2026-11-01"}).fetchall()
    finally:
        con.close()
    return Decimal(str(rows[0][-1]))


def test_each_header_gets_its_own_name() -> None:
    assert column_names(HEADERS) == ["date", "plant", "sales", "sales_2"]
    assert column_names(HINDI) == ["column", "column_2", "column_2_2", "column_2_2_2"]


def test_names_that_are_already_unique_stay() -> None:
    assert column_names(["Order no", "Value (₹ L)", "Due"]) == ["order_no", "value", "due"]
    # "Sales 2" is `sales_2` by its own header: a repeat before it doesn't take that name
    got = column_names(["Sales (Qty)", "Sales (₹)", "Sales 2"])
    assert got == ["sales", "sales_2_2", "sales_2"]


def test_a_personal_column_never_takes_the_name_of_one_that_is_read() -> None:
    headers = ["Customer (Phone)", "Customer (Name)"]
    assert column_names(headers, {"Customer (Phone)"}) == ["customer_2", "customer"]


@pytest.mark.parametrize("headers", [HEADERS, HINDI])
def test_the_catalogue_names_the_columns_the_store_has(tmp_path: Path, headers: list[str]) -> None:
    sheet = _sheet(headers)
    df = extract(sheet, detect(sheet, today=TODAY), today=TODAY)
    cols = _catalog(tmp_path, headers).tables[("Books", "Books", "Sales")].columns
    assert list(cols) == list(df.columns)
    assert [c.kind for c in cols.values()] == ["date", "text", "decimal", "decimal"]
    assert [c.header for c in cols.values()] == headers


def test_the_catalogue_and_the_store_agree_beside_a_personal_column(tmp_path: Path) -> None:
    headers = ["Date", "Customer (Phone)", "Customer (Name)", "Sales (₹)"]
    phone = "Customer (Phone)"
    sheet = _sheet(headers)
    df = extract(sheet, detect(sheet, today=TODAY), skip={phone}, today=TODAY)
    table = _catalog(tmp_path, headers, (phone,)).tables[("Books", "Books", "Sales")]
    assert list(df.columns) == ["date", "customer", "sales"]
    assert [c.name for c in table.columns.values() if not c.personal] == list(df.columns)
    assert table.personal == {"customer_2"}


@pytest.mark.parametrize(
    ("headers", "qty", "rupees", "date"),
    [(HEADERS, "sales", "sales_2", "date"), (HINDI, "column_2_2", "column_2_2_2", "column")],
)
def test_a_metric_on_the_rupee_column_adds_up_rupees(
    tmp_path: Path, headers: list[str], qty: str, rupees: str, date: str
) -> None:
    cat = _catalog(tmp_path, headers)
    assert _month_total(cat, tmp_path, headers, rupees, date) == QTY * 1500
    assert _month_total(cat, tmp_path, headers, qty, date) == QTY


@pytest.mark.parametrize("headers", [HEADERS, HINDI])
def test_the_scan_totals_are_each_columns_own(headers: list[str]) -> None:
    sheet = _sheet(headers)
    got = _column_totals(sheet, detect(sheet, today=TODAY), ())
    assert {h: Decimal(v) for h, v in got.items()} == {headers[2]: QTY, headers[3]: QTY * 1500}


def test_an_uploaded_header_finds_its_own_column(tmp_path: Path) -> None:
    table = _catalog(tmp_path, HEADERS).tables[("Books", "Books", "Sales")]

    def name(header: str) -> str | None:
        c = table.from_header(header)
        return c.name if c else None

    assert name("Sales (₹)") == "sales_2" and name(" sales (qty) ") == "sales"
    assert name("Plant (code)") == "plant"  # the only column with that name
    assert name("Sales (₹ L)") is None  # could be either: never a guess
    hindi = _catalog(tmp_path / "h", HINDI).tables[("Books", "Books", "Sales")]
    assert (c := hindi.from_header("राशि")) is not None and c.name == "column_2_2_2"
    assert hindi.from_header("कुल") is None
