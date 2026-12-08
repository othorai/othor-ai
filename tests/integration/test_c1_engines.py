# SPDX-License-Identifier: Apache-2.0
"""Connectors Set 1 (C1) against real engines, where a container is light enough to run:
ClickHouse, Oracle Free and SQL Server. Each test skips with its reason when its engine isn't
up. Snowflake, BigQuery and Redshift have no container; their checks run against recorded
answers (tests/unit/connectors/test_databases.py).

    docker run -d --name othor-c1-ch -p 18123:8123 -e CLICKHOUSE_PASSWORD=admin \\
        -e CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1 clickhouse/clickhouse-server:25.8
    docker run -d --name othor-c1-ora -p 11521:1521 -e ORACLE_PASSWORD=admin \\
        gvenzl/oracle-free:23-slim
    docker run -d --name othor-c1-ms -p 11433:1433 -e ACCEPT_EULA=Y \\
        -e MSSQL_SA_PASSWORD='Othor-c1-test!' mcr.microsoft.com/mssql/server:2022-latest

What each proves on the real engine: a read-only login passes Test connection and an admin is
refused; the scan finds the table with its kinds and never reads the personal column; and the
compiler's month, Monday week, day arithmetic, day difference and back-fill calendar give the
same dates as Python."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

import pytest
import sqlalchemy as sa
from sqlglot import exp

from othor.connectors.sql.engine import SqlCreds, make_engine
from othor.connectors.sql.query_log import QueryLog
from othor.connectors.sql.scan import check_connection, scan
from othor.ontology.compiler.build import _numbers_calendar
from othor.ontology.compiler.render import add_days, days_between, period, to_sql

pytestmark = pytest.mark.db

DAYS = [dt.date(2026, 11, 1), dt.date(2026, 11, 18), dt.date(2026, 12, 31)]


@dataclass
class Engine:
    kind: str  # compiler dialect
    admin: SqlCreds
    reader: SqlCreds
    schema: str
    setup: list[str]
    reader_setup: list[str]
    teardown: list[str] = field(default_factory=list)


def _ch() -> Engine:
    base = {"host": "localhost", "port": 18123, "database": "c1test", "ssl": "disable"}
    return Engine(
        "clickhouse",
        SqlCreds("clickhouse", user="default", password="admin", **{**base, "database": "default"}),  # type: ignore[arg-type]
        SqlCreds("clickhouse", user="othor_ro", password="ro-pass-1", **base),  # type: ignore[arg-type]
        "c1test",
        [
            "CREATE DATABASE IF NOT EXISTS c1test",
            "DROP TABLE IF EXISTS c1test.invoices",
            "CREATE TABLE c1test.invoices (id UInt32, plant String, amount Decimal(18, 2), "
            "invoice_date Date, email String) ENGINE = MergeTree ORDER BY id",
            "INSERT INTO c1test.invoices VALUES (1, 'Surat', 100.50, '2026-11-01', 'a@x.in'), "
            "(2, 'Tiruppur', 20.25, '2026-11-18', 'b@x.in')",
        ],
        [
            "DROP USER IF EXISTS othor_ro",
            "CREATE USER othor_ro IDENTIFIED BY 'ro-pass-1' SETTINGS readonly = 2",
            "GRANT SELECT ON c1test.* TO othor_ro",
        ],
    )


def _ora() -> Engine:
    base = {"host": "localhost", "port": 11521, "database": "FREEPDB1", "ssl": "disable"}
    return Engine(
        "oracle",
        SqlCreds("oracle", user="system", password="admin", **base),  # type: ignore[arg-type]
        SqlCreds("oracle", user="OTHOR_RO", password="ro_pass_1", schemas=("C1DATA",), **base),  # type: ignore[arg-type]
        "C1DATA",
        [
            "BEGIN EXECUTE IMMEDIATE 'DROP USER c1data CASCADE'; EXCEPTION WHEN OTHERS THEN NULL; END;",  # noqa: E501
            "CREATE USER c1data IDENTIFIED BY c1_pass_1 QUOTA UNLIMITED ON users",
            "CREATE TABLE c1data.invoices (id NUMBER(10), plant VARCHAR2(40), "
            "amount NUMBER(18, 2), invoice_date DATE, email VARCHAR2(80))",
            "INSERT INTO c1data.invoices VALUES (1, 'Surat', 100.50, DATE '2026-11-01', 'a@x.in')",
            "INSERT INTO c1data.invoices VALUES (2, 'Tiruppur', 20.25, DATE '2026-11-18', 'b@x.in')",  # noqa: E501
            "COMMIT",
        ],
        [
            "BEGIN EXECUTE IMMEDIATE 'DROP USER othor_ro CASCADE'; EXCEPTION WHEN OTHERS THEN NULL; END;",  # noqa: E501
            "CREATE USER othor_ro IDENTIFIED BY ro_pass_1",
            "GRANT CREATE SESSION TO othor_ro",
            "GRANT READ ON c1data.invoices TO othor_ro",
        ],
    )


def _ms() -> Engine:
    base = {"host": "localhost", "port": 11433, "ssl": "disable"}
    return Engine(
        "tsql",
        SqlCreds("mssql", user="sa", password="Othor-c1-test!", database="master", **base),  # type: ignore[arg-type]
        SqlCreds(
            "mssql",
            user="othor_ro",
            password="Ro-pass-1!",
            database="c1test",
            schemas=("dbo",),
            **base,
        ),  # type: ignore[arg-type]
        "dbo",
        [
            "IF DB_ID('c1test') IS NULL CREATE DATABASE c1test",
            "USE c1test",
            "IF OBJECT_ID('dbo.invoices') IS NOT NULL DROP TABLE dbo.invoices",
            "CREATE TABLE dbo.invoices (id INT, plant NVARCHAR(40), amount DECIMAL(18, 2), "
            "invoice_date DATE, email NVARCHAR(80))",
            "INSERT INTO dbo.invoices VALUES (1, 'Surat', 100.50, '2026-11-01', 'a@x.in'), "
            "(2, 'Tiruppur', 20.25, '2026-11-18', 'b@x.in')",
        ],
        [
            "USE c1test",
            "IF USER_ID('othor_ro') IS NOT NULL DROP USER othor_ro",
            "IF SUSER_ID('othor_ro') IS NOT NULL DROP LOGIN othor_ro",
            "CREATE LOGIN othor_ro WITH PASSWORD = 'Ro-pass-1!'",
            "CREATE USER othor_ro FOR LOGIN othor_ro",
            "ALTER ROLE db_datareader ADD MEMBER othor_ro",
        ],
    )


ENGINES = {"clickhouse": _ch, "oracle": _ora, "sqlserver": _ms}


def _up(c: SqlCreds) -> bool:
    try:
        eng = make_engine(c, timeout_s=5)
        with eng.connect() as conn:
            conn.exec_driver_sql("SELECT 1 FROM DUAL" if c.dialect == "oracle" else "SELECT 1")
        eng.dispose()
        return True
    except Exception:
        return False


@pytest.fixture(scope="module", params=sorted(ENGINES))
def engine(request: pytest.FixtureRequest) -> Engine:
    e = ENGINES[request.param]()
    if not _up(e.admin):
        pytest.skip(f"{request.param} isn't running (see this file's docstring for the container)")
    # setting up writes, so not through make_engine: its ClickHouse session can't write at all
    eng = (
        sa.create_engine(
            sa.URL.create("clickhousedb", "default", "admin", "localhost", 18123, "default")
        )
        if e.kind == "clickhouse"
        else make_engine(e.admin)
    )
    raw = eng.raw_connection()
    try:
        if e.kind == "tsql":  # CREATE DATABASE and LOGIN can't run in a transaction
            raw.driver_connection.autocommit = True  # type: ignore[union-attr]
        cur = raw.cursor()
        for sql in e.setup + e.reader_setup:
            cur.execute(sql)
        raw.commit()
    finally:
        raw.close()
        eng.dispose()
    return e


def test_reader_passes_and_admin_is_refused(engine: Engine):
    ok = check_connection(engine.reader)
    assert ok.ok, ok.message
    assert ok.message.startswith("Connected · read-only · ") and (ok.tables or 0) >= 1
    admin = engine.admin
    if engine.kind == "tsql":  # the admin on the same database
        admin = SqlCreds(**{**admin.__dict__, "database": "c1test", "schemas": ("dbo",)})
    if engine.kind == "oracle":
        admin = SqlCreds(**{**admin.__dict__, "schemas": ("C1DATA",)})
    bad = check_connection(admin)
    assert not bad.ok and bad.message.startswith("This user can change data."), bad.message
    assert bad.refused


def test_scan_finds_kinds_and_never_reads_the_personal_column(engine: Engine):
    log = QueryLog()
    tables = list(scan(engine.reader, log=log, today=dt.date(2026, 12, 1)))
    inv = next(t for t in tables if t.name.lower() == "invoices")
    kinds = {c.name.lower(): c.kind for c in inv.columns}
    assert kinds["amount"] == "decimal" and kinds["invoice_date"] == "date"
    assert kinds["plant"] == "text" and inv.row_count == 2
    email = next(c for c in inv.columns if c.name.lower() == "email")
    assert email.personal_kind and not email.stats
    reads = [e.sql for e in log.entries if "invoices" in e.sql.lower()]
    assert reads and all("email" not in s.lower() for s in reads)


def _one(engine: Engine, e: exp.Expr, params: dict[str, Any] | None = None) -> Any:
    sel = exp.select(exp.alias_(e, "v", quoted=True))
    if engine.kind == "oracle":
        sel = sel.from_(exp.Table(this=exp.to_identifier("DUAL")))
    sql = to_sql(sel, engine.kind)
    eng = make_engine(engine.reader)
    try:
        with eng.connect() as conn:
            v = conn.execute(sa.text(sql), params or {}).scalar()
    finally:
        eng.dispose()
    return v.date() if isinstance(v, dt.datetime) else v


def _day(v: dt.date) -> exp.Expr:
    return exp.cast(exp.Literal.string(v.isoformat()), "DATE")


@pytest.mark.parametrize("day", DAYS)
def test_month_and_monday_week_match_python(engine: Engine, day: dt.date):
    if engine.kind == "oracle":  # Oracle's DATE literal: TO_DATE is what CAST of text needs
        d: exp.Expr = exp.Anonymous(
            this="TO_DATE",
            expressions=[exp.Literal.string(day.isoformat()), exp.Literal.string("YYYY-MM-DD")],
        )
    else:
        d = _day(day)
    assert _one(engine, period(d.copy(), "month", engine.kind)) == day.replace(day=1)
    monday = day - dt.timedelta(days=day.weekday())
    assert _one(engine, period(d.copy(), "week", engine.kind)) == monday
    plus = add_days(exp.cast(exp.Placeholder(this="d"), "DATE"), exp.Literal.number(7), engine.kind)
    assert _one(engine, exp.cast(plus, "DATE"), {"d": day}) == day + dt.timedelta(days=7)


def test_days_between_is_fractional_days(engine: Engine):
    a = exp.cast(exp.Placeholder(this="a"), "TIMESTAMP")
    b = exp.cast(exp.Placeholder(this="b"), "TIMESTAMP")
    got = _one(
        engine,
        days_between(a, b, engine.kind),
        {"a": dt.datetime(2026, 11, 5, 12, 0), "b": dt.datetime(2026, 11, 1, 0, 0)},
    )
    assert float(got) == pytest.approx(4.5)


def test_backfill_calendar_lists_every_seventh_day(engine: Engine):
    cal = to_sql(_numbers_calendar(engine.kind), engine.kind)
    eng = make_engine(engine.reader)
    first, last = dt.date(2025, 1, 5), dt.date(2026, 12, 27)  # 104 Sundays
    try:
        with eng.connect() as conn:
            rows = conn.execute(sa.text(cal), {"from": first, "to": last}).all()
    finally:
        eng.dispose()
    got = sorted(r[0].date() if isinstance(r[0], dt.datetime) else r[0] for r in rows)
    want = [first + dt.timedelta(days=7 * i) for i in range(104)]
    assert got == want
