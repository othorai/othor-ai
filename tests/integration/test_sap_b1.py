# SPDX-License-Identifier: Apache-2.0
"""The SAP pack against a real SQL Server (Business One's usual database): a B1-shaped company
with planted values (tests/fixtures/sap_b1) read through the SQL Server connector. Skips when
the container isn't up:

    docker run -d --platform linux/amd64 --name othor-c1-ms -p 11433:1433 -e ACCEPT_EULA=Y \\
        -e MSSQL_SA_PASSWORD='Othor-c1-test!' mcr.microsoft.com/mssql/server:2022-latest

What it proves: the read-only login passes Test connection; the scan recognises Business One,
finds every SAP personal column and never names one (nor sends a planted personal value) in any
statement; and the drafted Business Model, compiled for SQL Server and run read-only, gives the
planted values."""

from __future__ import annotations

from decimal import Decimal

import pytest
import sqlalchemy as sa

from othor.connectors import sap
from othor.connectors.sql.engine import SqlCreds, make_engine
from othor.connectors.sql.query_log import QueryLog, identifiers
from othor.connectors.sql.scan import check_connection, scan
from othor.ontology.compiler.catalog import Catalog, ColumnInfo, TableInfo
from othor.ontology.types import validate_body
from othor.setup.compute import Runner, compile_drafts
from othor.setup.rules_draft import rule_drafts
from tests.fixtures import sap_b1

pytestmark = pytest.mark.db

DB = "sapb1test"
BASE = {"host": "localhost", "port": 11433, "ssl": "disable"}
ADMIN = SqlCreds("mssql", user="sa", password="Othor-c1-test!", database="master", **BASE)  # type: ignore[arg-type]
READER = SqlCreds(
    "mssql", user="othor_sap_ro", password="Ro-pass-1!", database=DB, schemas=("dbo",), **BASE
)  # type: ignore[arg-type]
COMPANY = {
    "fiscal_year_start_month": 4,
    "timezone": "Asia/Kolkata",
    "currency": "INR",
    "number_format": "indian",
    "week_starts": "monday",
}


def _up(c: SqlCreds) -> bool:
    try:
        eng = make_engine(c, timeout_s=5)
        with eng.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        eng.dispose()
        return True
    except Exception:
        return False


@pytest.fixture(scope="module")
def b1() -> None:
    if not _up(ADMIN):
        pytest.skip("SQL Server isn't running (see this file's docstring for the container)")
    eng = make_engine(ADMIN)
    raw = eng.raw_connection()
    try:
        raw.driver_connection.autocommit = True  # type: ignore[union-attr]
        cur = raw.cursor()
        for sql in [
            *sap_b1.mssql_setup(DB),
            "IF USER_ID('othor_sap_ro') IS NOT NULL DROP USER othor_sap_ro",
            "IF SUSER_ID('othor_sap_ro') IS NOT NULL DROP LOGIN othor_sap_ro",
            "CREATE LOGIN othor_sap_ro WITH PASSWORD = 'Ro-pass-1!'",
            "CREATE USER othor_sap_ro FOR LOGIN othor_sap_ro",
            "ALTER ROLE db_datareader ADD MEMBER othor_sap_ro",
        ]:
            cur.execute(sql)
    finally:
        raw.close()
        eng.dispose()


def test_the_read_only_login_passes(b1):
    ok = check_connection(READER)
    assert ok.ok, ok.message
    assert ok.tables == len(sap_b1.TABLES)


@pytest.fixture(scope="module")
def scanned(b1):
    log = QueryLog()
    return list(scan(READER, log=log, today=sap_b1.TODAY)), log


def test_the_scan_recognises_business_one_and_reads_no_personal_column(scanned):
    tables, log = scanned
    by = {t.name: t for t in tables}
    assert sap.label(by) == "SAP Business One"
    for name, want in sap_b1.PERSONAL.items():
        got = {c.name for c in by[name].columns if c.personal_kind}
        assert got == want, name
        assert all(not c.stats for c in by[name].columns if c.personal_kind), name
    assert by["OINV"].sorted.use == "metric_source"
    assert by["OCRD"].sorted.use == "excluded"
    for e in log.entries:
        ids = identifiers(e.sql)
        for t, cols in sap_b1.PERSONAL.items():
            if t.lower() in ids:
                assert not ids & {c.lower() for c in cols}, e.sql
        assert sap_b1.SECRET not in e.sql


def _catalog(tables) -> Catalog:
    cat = Catalog()
    cat.sources[DB] = ("00000000-0000-0000-0000-0000000000b1", "sqlserver")
    for t in tables:
        cat.tables[(DB, t.schema, t.name)] = TableInfo(
            "00000000-0000-0000-0000-0000000000b1",
            DB,
            "sqlserver",
            t.schema,
            t.name,
            f"k-{t.name}",
            t.sorted.use,
            False,
            {
                c.name.lower(): ColumnInfo(c.name, c.kind, c.personal_kind is not None)
                for c in t.columns
            },
            row_count=t.row_count,
        )
    return cat


def test_the_drafted_business_model_gives_the_planted_values(scanned):
    tables, _ = scanned
    cat = _catalog(tables)
    got = rule_drafts(cat, [], rules=[], vocabulary=[])
    assert [d.key for d in got] == list(sap_b1.KEYS)
    spec, errors = compile_drafts(
        {}, {("metric", d.key): validate_body("metric", d.body) for d in got}, cat, COMPANY
    )
    assert errors == {}
    personal = {t.name.lower(): cat.tables[(DB, t.schema, t.name)].personal for t in tables}
    log = QueryLog(personal={k: v for k, v in personal.items() if v})
    run = Runner(spec, cat, lambda _s: READER, log)
    try:
        for key in sap_b1.KEYS:
            v = run.value(key, sap_b1.TODAY)
            assert v.state == "ok", (key, v)
            assert abs(v.value - sap_b1.EXPECTED[key]) < Decimal("0.0001"), (key, v.value)
    finally:
        run.close()
    assert log.entries  # every statement went through the guard
    for e in log.entries:
        assert sap_b1.SECRET not in e.sql


def test_the_reader_cannot_write(b1):
    eng = make_engine(READER)
    try:
        with eng.connect() as conn, pytest.raises(sa.exc.DBAPIError):
            conn.exec_driver_sql("UPDATE dbo.OINV SET DocTotal = 0")
    finally:
        eng.dispose()
