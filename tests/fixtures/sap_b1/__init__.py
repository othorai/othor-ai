# SPDX-License-Identifier: Apache-2.0
"""A small SAP Business One-shaped company (the SAP pack, 12 Dec 2026) with planted values.

The tables and columns are B1's own names (SDK table reference 10.0), cut down to what the pack
reads plus the personal columns it must never read. Every row is synthetic: codes such as C001
and names such as "Test Customer One" are made up. The expected values below are worked out by
hand from the rows (see the comments), for TODAY = 2 Dec 2026:

- month window: November 2026; day window: 1 Dec 2026; week window: Mon 23 – Sun 29 Nov.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

TODAY = dt.date(2026, 12, 2)
SCHEMA = "dbo"

# (column, SQL Server type, scan kind)
TABLES: dict[str, list[tuple[str, str, str]]] = {
    "OINV": [
        ("DocEntry", "INT", "int"),
        ("DocNum", "INT", "int"),
        ("DocDate", "DATETIME", "timestamp"),
        ("CardCode", "NVARCHAR(15)", "text"),
        ("CardName", "NVARCHAR(100)", "text"),
        ("Address", "NVARCHAR(254)", "text"),
        ("LicTradNum", "NVARCHAR(32)", "text"),
        ("DocTotal", "NUMERIC(19, 6)", "decimal"),
        ("VatSum", "NUMERIC(19, 6)", "decimal"),
        ("PaidToDate", "NUMERIC(19, 6)", "decimal"),
        ("DocStatus", "CHAR(1)", "text"),
        ("CANCELED", "CHAR(1)", "text"),
        ("SlpCode", "INT", "int"),
    ],
    "ORIN": [
        ("DocEntry", "INT", "int"),
        ("DocDate", "DATETIME", "timestamp"),
        ("CardCode", "NVARCHAR(15)", "text"),
        ("CardName", "NVARCHAR(100)", "text"),
        ("Address", "NVARCHAR(254)", "text"),
        ("LicTradNum", "NVARCHAR(32)", "text"),
        ("DocTotal", "NUMERIC(19, 6)", "decimal"),
        ("VatSum", "NUMERIC(19, 6)", "decimal"),
        ("CANCELED", "CHAR(1)", "text"),
    ],
    "ORDR": [
        ("DocEntry", "INT", "int"),
        ("DocDate", "DATETIME", "timestamp"),
        ("CardCode", "NVARCHAR(15)", "text"),
        ("CardName", "NVARCHAR(100)", "text"),
        ("Address", "NVARCHAR(254)", "text"),
        ("LicTradNum", "NVARCHAR(32)", "text"),
        ("DocTotal", "NUMERIC(19, 6)", "decimal"),
        ("VatSum", "NUMERIC(19, 6)", "decimal"),
        ("CANCELED", "CHAR(1)", "text"),
    ],
    "ORCT": [
        ("DocEntry", "INT", "int"),
        ("DocDate", "DATETIME", "timestamp"),
        ("CardCode", "NVARCHAR(15)", "text"),
        ("CardName", "NVARCHAR(100)", "text"),
        ("Address", "NVARCHAR(254)", "text"),
        ("DocTotal", "NUMERIC(19, 6)", "decimal"),
        ("Canceled", "CHAR(1)", "text"),
        ("DocType", "CHAR(1)", "text"),
    ],
    "OJDT": [
        ("TransId", "INT", "int"),
        ("RefDate", "DATETIME", "timestamp"),
        ("TransType", "NVARCHAR(20)", "text"),
    ],
    "JDT1": [
        ("TransId", "INT", "int"),
        ("Line_ID", "INT", "int"),
        ("Account", "NVARCHAR(15)", "text"),
        ("ShortName", "NVARCHAR(15)", "text"),
        ("Debit", "NUMERIC(19, 6)", "decimal"),
        ("Credit", "NUMERIC(19, 6)", "decimal"),
        ("RefDate", "DATETIME", "timestamp"),
        ("TransType", "NVARCHAR(20)", "text"),
    ],
    "OINM": [
        ("TransNum", "INT", "int"),
        ("DocDate", "DATETIME", "timestamp"),
        ("ItemCode", "NVARCHAR(50)", "text"),
        ("Warehouse", "NVARCHAR(8)", "text"),
        ("InQty", "NUMERIC(19, 6)", "decimal"),
        ("OutQty", "NUMERIC(19, 6)", "decimal"),
        ("TransValue", "NUMERIC(19, 6)", "decimal"),
    ],
    "OCRD": [
        ("CardCode", "NVARCHAR(15)", "text"),
        ("CardName", "NVARCHAR(100)", "text"),
        ("CardType", "CHAR(1)", "text"),
        ("Phone1", "NVARCHAR(20)", "text"),
        ("Phone2", "NVARCHAR(20)", "text"),
        ("Cellular", "NVARCHAR(50)", "text"),
        ("Fax", "NVARCHAR(20)", "text"),
        ("E_Mail", "NVARCHAR(100)", "text"),
        ("Address", "NVARCHAR(100)", "text"),
        ("City", "NVARCHAR(100)", "text"),
        ("ZipCode", "NVARCHAR(20)", "text"),
        ("MailAddres", "NVARCHAR(100)", "text"),
        ("CntctPrsn", "NVARCHAR(90)", "text"),
        ("LicTradNum", "NVARCHAR(32)", "text"),
        ("Balance", "NUMERIC(19, 6)", "decimal"),
        ("GroupCode", "INT", "int"),
    ],
    "OCPR": [
        ("CntctCode", "INT", "int"),
        ("CardCode", "NVARCHAR(15)", "text"),
        ("Name", "NVARCHAR(50)", "text"),
        ("Tel1", "NVARCHAR(20)", "text"),
        ("E_MailL", "NVARCHAR(100)", "text"),
    ],
    "OHEM": [
        ("empID", "INT", "int"),
        ("firstName", "NVARCHAR(50)", "text"),
        ("lastName", "NVARCHAR(50)", "text"),
        ("salary", "NUMERIC(19, 6)", "decimal"),
    ],
    "OSLP": [
        ("SlpCode", "INT", "int"),
        ("SlpName", "NVARCHAR(155)", "text"),
        ("Mobil", "NVARCHAR(50)", "text"),
        ("Email", "NVARCHAR(100)", "text"),
    ],
    "OITM": [
        ("ItemCode", "NVARCHAR(50)", "text"),
        ("ItemName", "NVARCHAR(200)", "text"),
        ("OnHand", "NUMERIC(19, 6)", "decimal"),
        ("AvgPrice", "NUMERIC(19, 6)", "decimal"),
    ],
}

# the columns the pack must never read (non-negotiable 3)
PERSONAL: dict[str, set[str]] = {
    "OINV": {"CardName", "Address", "LicTradNum"},
    "ORIN": {"CardName", "Address", "LicTradNum"},
    "ORDR": {"CardName", "Address", "LicTradNum"},
    "ORCT": {"CardName", "Address"},
    "OCRD": {
        "CardName",
        "Phone1",
        "Phone2",
        "Cellular",
        "Fax",
        "E_Mail",
        "Address",
        "City",
        "ZipCode",
        "MailAddres",
        "CntctPrsn",
        "LicTradNum",
    },
    "OCPR": {"CntctCode", "CardCode", "Name", "Tel1", "E_MailL"},  # the whole table
    "OHEM": {"empID", "firstName", "lastName", "salary"},  # the whole table
    "OSLP": {"SlpName", "Mobil", "Email"},
}
# a value planted in every personal column: it must never appear in a query
SECRET = "Test Customer One"


def _d(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


N = "N"
ROWS: dict[str, list[tuple]] = {
    # DocEntry, DocNum, DocDate, CardCode, CardName, Address, LicTradNum, DocTotal, VatSum,
    # PaidToDate, DocStatus, CANCELED, SlpCode
    "OINV": [
        (1, 1, _d("2026-10-20"), "C001", SECRET, SECRET, SECRET, 118000, 18000, 118000, "C", N, 1),
        (2, 2, _d("2026-11-05"), "C001", SECRET, SECRET, SECRET, 236000, 36000, 100000, "O", N, 1),
        (3, 3, _d("2026-11-12"), "C002", SECRET, SECRET, SECRET, 59000, 9000, 0, "O", N, 2),
        (4, 4, _d("2026-11-15"), "C003", SECRET, SECRET, SECRET, 11800, 1800, 0, "C", "Y", 2),
        (5, 5, _d("2026-11-15"), "C003", SECRET, SECRET, SECRET, 11800, 1800, 0, "C", "C", 2),
        (6, 6, _d("2026-11-28"), "C002", SECRET, SECRET, SECRET, 35400, 5400, 0, "O", N, 2),
        (7, 7, _d("2026-12-01"), "C001", SECRET, SECRET, SECRET, 23600, 3600, 0, "O", N, 1),
    ],
    "ORIN": [
        (1, _d("2026-11-20"), "C001", SECRET, SECRET, SECRET, 23600, 3600, N),
        (2, _d("2026-11-21"), "C002", SECRET, SECRET, SECRET, 5900, 900, "Y"),
    ],
    "ORDR": [
        (1, _d("2026-11-02"), "C001", SECRET, SECRET, SECRET, 590000, 90000, N),
        (2, _d("2026-11-10"), "C002", SECRET, SECRET, SECRET, 118000, 18000, "Y"),
        (3, _d("2026-10-30"), "C002", SECRET, SECRET, SECRET, 100, 0, N),
    ],
    # DocEntry, DocDate, CardCode, CardName, Address, DocTotal, Canceled, DocType
    "ORCT": [
        (1, _d("2026-10-25"), "C001", SECRET, SECRET, 118000, N, "C"),
        (2, _d("2026-11-25"), "C001", SECRET, SECRET, 100000, N, "C"),
        (3, _d("2026-11-26"), "C002", SECRET, SECRET, 5000, "Y", "C"),
        (4, _d("2026-11-27"), "", SECRET, SECRET, 7000, N, "A"),
        (5, _d("2026-11-18"), "C002", SECRET, SECRET, 1000, N, "C"),
    ],
    "OJDT": [(i, _d("2026-11-01"), "13") for i in range(1, 4)],
    # TransId, Line_ID, Account, ShortName, Debit, Credit, RefDate, TransType
    "JDT1": [
        # invoices (13): the customer's line, and the revenue and tax lines (ShortName = Account)
        (1, 0, "120000", "C001", 118000, 0, _d("2026-10-20"), "13"),
        (1, 1, "400000", "400000", 0, 100000, _d("2026-10-20"), "13"),
        (1, 2, "230000", "230000", 0, 18000, _d("2026-10-20"), "13"),
        (2, 0, "120000", "C001", 236000, 0, _d("2026-11-05"), "13"),
        (2, 1, "400000", "400000", 0, 236000, _d("2026-11-05"), "13"),
        (3, 0, "120000", "C002", 59000, 0, _d("2026-11-12"), "13"),
        (4, 0, "120000", "C003", 11800, 0, _d("2026-11-15"), "13"),
        (5, 0, "120000", "C003", 0, 11800, _d("2026-11-15"), "13"),  # its cancellation
        (6, 0, "120000", "C002", 35400, 0, _d("2026-11-28"), "13"),
        (7, 0, "120000", "C001", 23600, 0, _d("2026-12-01"), "13"),
        # credit note (14)
        (8, 0, "120000", "C001", 0, 23600, _d("2026-11-20"), "14"),
        # payments received (24), one cancelled and reversed
        (9, 0, "120000", "C001", 0, 118000, _d("2026-10-25"), "24"),
        (10, 0, "120000", "C001", 0, 100000, _d("2026-11-25"), "24"),
        (11, 0, "120000", "C002", 0, 1000, _d("2026-11-18"), "24"),
        (12, 0, "120000", "C002", 0, 5000, _d("2026-11-26"), "24"),
        (13, 0, "120000", "C002", 5000, 0, _d("2026-11-26"), "24"),
        # not money customers owe: a supplier's invoice (18) and a manual entry (30)
        (14, 0, "210000", "V001", 0, 50000, _d("2026-11-10"), "18"),
        (15, 0, "120000", "C001", 999, 0, _d("2026-11-10"), "30"),
    ],
    # TransNum, DocDate, ItemCode, Warehouse, InQty, OutQty, TransValue
    "OINM": [
        (1, _d("2026-09-01"), "I001", "01", 1000, 0, 500000),
        (2, _d("2026-10-10"), "I001", "01", 0, 200, -100000),
        (3, _d("2026-11-15"), "I001", "01", 100, 0, 60000),
        (4, _d("2026-12-01"), "I001", "01", 0, 50, -30000),
    ],
    "OCRD": [
        (
            "C001",
            SECRET,
            "C",
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            136000,
            100,
        ),
        (
            "C002",
            SECRET,
            "C",
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            93400,
            100,
        ),
        (
            "V001",
            SECRET,
            "S",
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            SECRET,
            -50000,
            101,
        ),
    ],
    "OCPR": [(1, "C001", SECRET, SECRET, SECRET)],
    "OHEM": [(1, SECRET, SECRET, 99999)],
    "OSLP": [(1, SECRET, SECRET, SECRET), (2, SECRET, SECRET, SECRET)],
    "OITM": [("I001", "Cotton fabric", 850, 500)],
}

# Expected values, worked out from the rows above
EXPECTED: dict[str, Decimal] = {
    # Nov: 200,000 + 50,000 + 30,000 (invoice 4 cancelled, 5 is its cancellation)
    "invoiced_value": Decimal("280000"),
    # Nov: 20,000 (the second is cancelled)
    "credit_note_value": Decimal("20000"),
    "net_revenue": Decimal("260000"),
    # as of 1 Dec: invoices 2, 3, 6, 7 open: 136,000 (C001: 236,000 − 100,000 paid; 23,600 credited;
    # 23,600 new) + 93,400 (C002: 59,000 + 35,400 − 1,000) = 229,400
    "receivables_open": Decimal("229400"),
    # Nov: as of 30 Nov, 229,400 − 23,600 (invoice 7 is 1 Dec) = 205,800; × 30 ÷ 260,000
    "days_to_get_paid": Decimal("205800") / Decimal("260000") * 30,
    # week 23–29 Nov: 100,000 (one cancelled, one to an account, one the week before)
    "collections": Decimal("100000"),
    # Nov: 500,000 (one cancelled, one in October)
    "orders_value": Decimal("500000"),
    # as of 30 Nov: 500,000 − 100,000 + 60,000
    "stock_value": Decimal("460000"),
}
KEYS = (
    "invoiced_value",
    "credit_note_value",
    "net_revenue",
    "receivables_open",
    "days_to_get_paid",
    "collections",
    "orders_value",
    "stock_value",
)


def facts() -> list:
    """What the scan knows of each table: names and kinds, row counts (no values)."""
    from othor.connectors.classify import Col, TableFacts

    return [
        TableFacts(SCHEMA, name, tuple(Col(c, k) for c, _t, k in cols), len(ROWS.get(name, [])))
        for name, cols in TABLES.items()
    ]


def catalog(source: str = "SBODEMOIN", kind: str = "sqlserver", duck: bool = False):
    """The compiler's catalog of the company as the scan would leave it: personal columns
    marked by the shared rules, use by `classify`. `duck`: tables read from DuckDB (the unit
    tests compute the drafts there, the integration test on SQL Server)."""
    from othor.connectors.classify import classify, personal_columns
    from othor.ontology.compiler.catalog import Catalog, ColumnInfo, TableInfo

    cat = Catalog()
    cat.sources[source] = ("00000000-0000-0000-0000-0000000000b1", kind)
    for t in facts():
        personal = {c for c, _k in personal_columns(t)}
        use = classify(t, TODAY).use
        cat.tables[(source, SCHEMA, t.name)] = TableInfo(
            "00000000-0000-0000-0000-0000000000b1",
            source,
            kind,
            SCHEMA,
            t.name,
            f"k-{t.name}",
            use,
            False,
            {c.name.lower(): ColumnInfo(c.name, c.kind, c.name in personal) for c in t.columns},
            duck_table=f"sap_{t.name.lower()}" if duck else None,
            row_count=t.row_count,
        )
    return cat


def load_duckdb(path: str) -> None:
    """The rows into a DuckDB file, one table per B1 table (sap_oinv …)."""
    import duckdb

    duck_type = {"int": "INTEGER", "decimal": "DECIMAL(19, 6)", "timestamp": "TIMESTAMP"}
    con = duckdb.connect(path)
    try:
        for name, cols in TABLES.items():
            defs = ", ".join(f'"{c}" {duck_type.get(k, "VARCHAR")}' for c, _t, k in cols)
            con.execute(f'CREATE TABLE "sap_{name.lower()}" ({defs})')
            marks = ", ".join("?" for _ in cols)
            for row in ROWS.get(name, []):
                con.execute(f'INSERT INTO "sap_{name.lower()}" VALUES ({marks})', list(row))
    finally:
        con.close()


def mssql_setup(database: str) -> list[str]:
    """CREATE and INSERT statements for SQL Server (run as the admin)."""
    out = [f"IF DB_ID('{database}') IS NULL CREATE DATABASE {database}", f"USE {database}"]
    for name, cols in TABLES.items():
        out.append(f"IF OBJECT_ID('dbo.{name}') IS NOT NULL DROP TABLE dbo.{name}")
        out.append(f"CREATE TABLE dbo.{name} ({', '.join(f'[{c}] {t}' for c, t, _k in cols)})")
        for row in ROWS.get(name, []):
            vals = ", ".join(_sql_value(v) for v in row)
            out.append(f"INSERT INTO dbo.{name} VALUES ({vals})")
    return out


def _sql_value(v: object) -> str:
    if isinstance(v, dt.datetime):
        return f"'{v:%Y-%m-%dT%H:%M:%S}'"
    if isinstance(v, str):
        return "N'" + v.replace("'", "''") + "'"
    return str(v)
