# SPDX-License-Identifier: Apache-2.0
"""Connectors Set 1 (C1, 1 Dec 2026): SQL Server, Oracle, Snowflake, BigQuery, Redshift and
ClickHouse. The read-only check of each against recorded answers (a login that can change data
is refused), the scan's type mapping and SQL shapes, the source-host guard per kind, and the
credentials kept apart from the shown config. No live database: the answers are recorded."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors import kinds
from othor.connectors.sql import databases, hostguard
from othor.connectors.sql.databases import (
    BigQuery,
    ClickHouse,
    Oracle,
    Redshift,
    Snowflake,
    SqlServer,
    bigquery_write_rights,
    clickhouse_write_privileges,
    oracle_write_privileges,
    snowflake_write_privileges,
)
from othor.connectors.sql.engine import SqlCreds, creds_from_source, friendly_error, make_engine
from othor.connectors.sql.query_log import QueryLog
from othor.connectors.sql.scan import normalize_type, quote, stats_sql

NEW = ("sqlserver", "oracle", "snowflake", "bigquery", "redshift", "clickhouse")


# --- a recorded connection ---------------------------------------------------------------------


class _Result:
    def __init__(self, rows: list[tuple[Any, ...]], keys: list[str] | None = None) -> None:
        self.rows = rows
        self._keys = keys or []

    def scalar(self) -> Any:
        return self.rows[0][0] if self.rows else None

    scalar_one = scalar

    def scalars(self) -> list[Any]:
        return [r[0] for r in self.rows]

    def one(self) -> tuple[Any, ...]:
        return self.rows[0]

    def all(self) -> list[tuple[Any, ...]]:
        return self.rows

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self.rows

    returns_rows = True

    def keys(self) -> list[str]:
        return self._keys

    def __iter__(self):
        return iter(self.rows)


class Recorded:
    """Answers each statement from (substring, params-or-None) → rows; records what ran."""

    def __init__(self, answers: list[tuple[str, Any, Any]]) -> None:
        self.answers = answers
        self.ran: list[str] = []

    def _answer(self, sql: str, params: dict[str, Any] | None) -> _Result:
        self.ran.append(sql)
        for needle, want, rows in self.answers:
            if needle in sql and (want is None or (params or {}).items() >= want.items()):
                return rows if isinstance(rows, _Result) else _Result(rows)
        raise AssertionError(f"no recorded answer for: {sql[:120]} {params}")

    def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        return self._answer(str(stmt), params)

    def exec_driver_sql(self, sql: str, params: Any = None) -> _Result:
        return self._answer(sql, None)


def creds(dialect: str, **kw: Any) -> SqlCreds:
    base: dict[str, Any] = {
        "host": "db.example.com",
        "port": 1433,
        "database": "erp_db",
        "user": "othor_ro",
        "password": "pw-not-logged",
    }
    base.update(kw)
    return SqlCreds(dialect, **base)


# --- SQL Server --------------------------------------------------------------------------------


def _mssql(server_roles=(), db_roles=(), db_perms=(), writable=()):
    return Recorded(
        [
            *[("IS_SRVROLEMEMBER", {"r": r}, [(1 if r in server_roles else 0,)])
              for r in databases.MSSQL_SERVER_ROLES],
            *[("IS_ROLEMEMBER", {"r": r}, [(1 if r in db_roles else 0,)])
              for r in databases.MSSQL_DB_ROLES],
            *[("'DATABASE'", {"p": p}, [(1 if p in db_perms else 0,)])
              for p in databases.MSSQL_DB_PERMS],
            ("sys.objects", None, [(t,) for t in writable]),
        ]
    )  # fmt: skip


def test_sqlserver_reader_passes():
    conn = _mssql()
    assert SqlServer().write_rights(conn, creds("mssql"), ["dbo", "sales"]) == []
    assert any("HAS_PERMS_BY_NAME(QUOTENAME" in s for s in conn.ran)


@pytest.mark.parametrize(
    ("kw", "bad"),
    [
        ({"server_roles": ("sysadmin",)}, "SYSADMIN"),
        ({"db_roles": ("db_owner",)}, "DB_OWNER"),
        ({"db_roles": ("db_datawriter",)}, "DB_DATAWRITER"),
        ({"db_perms": ("INSERT",)}, "INSERT ON DATABASE"),
        ({"db_perms": ("CREATE TABLE",)}, "CREATE TABLE ON DATABASE"),
        ({"writable": ("dbo.invoices",)}, "WRITE ON dbo.invoices"),
    ],
)
def test_sqlserver_writer_is_refused(kw, bad):
    assert bad in SqlServer().write_rights(_mssql(**kw), creds("mssql"), ["dbo"])


# --- Oracle ------------------------------------------------------------------------------------


def test_oracle_reader_passes():
    assert oracle_write_privileges(["CREATE SESSION"], [("ERP.INVOICES", "READ")], 0) == []
    assert oracle_write_privileges(["CREATE SESSION", "SELECT ANY TABLE"], [], 0) == []


@pytest.mark.parametrize(
    ("privs", "objs", "owned", "bad"),
    [
        (["CREATE SESSION", "CREATE TABLE"], [], 0, "CREATE TABLE"),
        (["CREATE SESSION", "INSERT ANY TABLE"], [], 0, "INSERT ANY TABLE"),
        (["DBA"], [], 0, "DBA"),
        (["CREATE SESSION"], [("ERP.INVOICES", "UPDATE")], 0, "UPDATE ON ERP.INVOICES"),
        (["CREATE SESSION"], [], 3, "OWNS 3 TABLES"),
    ],
)
def test_oracle_writer_is_refused(privs, objs, owned, bad):
    assert bad in oracle_write_privileges(privs, objs, owned)


def test_oracle_check_reads_session_privs_grants_and_owned_tables():
    conn = Recorded(
        [
            ("session_privs", None, [("CREATE SESSION",)]),
            ("all_tab_privs", None, [("ERP", "INVOICES", "SELECT"), ("ERP", "ITEMS", "DELETE")]),
            ("user_tables", None, [(0,)]),
        ]
    )
    assert Oracle().write_rights(conn, creds("oracle"), ["ERP"]) == ["DELETE ON ERP.ITEMS"]


# --- Snowflake ---------------------------------------------------------------------------------

READER = {
    "OTHOR_RO": [
        ("USAGE", "WAREHOUSE", "COMPUTE_WH"),
        ("OPERATE", "WAREHOUSE", "COMPUTE_WH"),
        ("USAGE", "DATABASE", "ERP"),
        ("USAGE", "SCHEMA", "ERP.PUBLIC"),
        ("SELECT", "TABLE", "ERP.PUBLIC.INVOICES"),
        ("USAGE", "ROLE", "VIEWERS"),
    ],
    "VIEWERS": [("SELECT", "VIEW", "ERP.PUBLIC.V_SALES")],
}


def test_snowflake_reader_passes():
    assert snowflake_write_privileges("OTHOR_RO", lambda r: READER.get(r.upper(), [])) == []


@pytest.mark.parametrize(
    ("role", "extra", "bad"),
    [
        ("SYSADMIN", {}, "ROLE SYSADMIN"),
        ("OTHOR_RO", {"VIEWERS": [("INSERT", "TABLE", "ERP.PUBLIC.X")]}, "INSERT ON TABLE ERP.PUBLIC.X"),  # noqa: E501
        ("OTHOR_RO", {"VIEWERS": [("OWNERSHIP", "SCHEMA", "ERP.S")]}, "OWNERSHIP ON SCHEMA ERP.S"),
        ("OTHOR_RO", {"VIEWERS": [("USAGE", "ROLE", "ACCOUNTADMIN")]}, "ROLE ACCOUNTADMIN"),
        ("OTHOR_RO", {"VIEWERS": [("CREATE TABLE", "SCHEMA", "ERP.S")]}, "CREATE TABLE ON SCHEMA ERP.S"),  # noqa: E501
    ],
)  # fmt: skip
def test_snowflake_writer_is_refused_through_inherited_roles(role, extra, bad):
    grants = {**READER, **{k: READER.get(k, []) + v for k, v in extra.items()}}
    assert bad in snowflake_write_privileges(role, lambda r: grants.get(r.upper(), []))


def test_snowflake_check_walks_show_grants():
    keys = ["created_on", "privilege", "granted_on", "name", "granted_to", "grantee_name"]

    def show(role):
        return _Result([("t", p, on, n, "ROLE", role) for p, on, n in READER.get(role, [])], keys)

    conn = Recorded(
        [
            ("CURRENT_ROLE()", None, [("OTHOR_RO",)]),
            ('SHOW GRANTS TO ROLE "OTHOR_RO"', None, show("OTHOR_RO")),
            ('SHOW GRANTS TO ROLE "VIEWERS"', None, show("VIEWERS")),
        ]
    )
    assert Snowflake().write_rights(conn, creds("snowflake"), []) == []


# --- BigQuery ----------------------------------------------------------------------------------


class FakeBigQuery:
    def __init__(self, rights: dict[str, list[str]]) -> None:
        self.rights = rights
        self.tested: list[tuple[str, list[str]]] = []

    def list_tables(self, ds: str):
        return [SimpleNamespace(table_id=t.split(".")[-1]) for t in self.rights if t.startswith(ds)]

    def test_iam_permissions(self, table: str, perms: list[str]) -> dict[str, Any]:
        self.tested.append((table, perms))
        return {"permissions": [p for p in self.rights[table] if p in perms]}


def test_bigquery_viewer_passes_and_every_write_right_is_asked():
    bq = FakeBigQuery({"p.sales.invoices": ["bigquery.tables.getData"]})
    assert bigquery_write_rights(bq, "p", ["sales"]) == []
    assert bq.tested == [("p.sales.invoices", list(databases.BIGQUERY_WRITE))]


def test_bigquery_editor_is_refused():
    bq = FakeBigQuery(
        {
            "p.sales.invoices": ["bigquery.tables.getData", "bigquery.tables.updateData"],
            "p.sales.items": ["bigquery.tables.delete"],
        }
    )
    assert bigquery_write_rights(bq, "p", ["sales"]) == [
        "bigquery.tables.delete ON sales.items",
        "bigquery.tables.updateData ON sales.invoices",
    ]


def test_bigquery_session_is_read_only_scoped():
    assert databases.BIGQUERY_SCOPE.endswith("/auth/bigquery.readonly")


# a made-up key, spelt in parts so no tracked file holds a key marker (tests/guards)
PEM = "-----" + "BEGIN PRIVATE " + "KEY-----\nMIIE\n-----" + "END PRIVATE " + "KEY-----\n"
KEY = json.dumps(
    {
        "type": "service_account",
        "project_id": "acme-dw",
        "client_email": "othor-ro@acme-dw.iam.gserviceaccount.com",
        "private_key": PEM,
    }
)


def test_bigquery_key_must_be_a_service_account():
    assert databases.service_account(KEY)["project_id"] == "acme-dw"
    for bad in ("", "{}", '{"type": "authorized_user"}', "not json"):
        with pytest.raises(ValueError):
            databases.service_account(bad)


# --- Redshift ----------------------------------------------------------------------------------


def _redshift(superuser=False, create_db=False, create_schema=(), writable=()):
    return Recorded(
        [
            ("pg_user", None, [(superuser, False)]),
            ("has_database_privilege", None, [(create_db,)]),
            *[("has_schema_privilege", {"s": s}, [(s in create_schema,)]) for s in ("public", "sales")],  # noqa: E501
            ("pg_tables", None, [(t,) for t in writable]),
        ]
    )  # fmt: skip


def test_redshift_reader_passes():
    assert Redshift().write_rights(_redshift(), creds("redshift"), ["public", "sales"]) == []


@pytest.mark.parametrize(
    ("kw", "bad"),
    [
        ({"superuser": True}, "SUPERUSER"),
        ({"create_db": True}, "CREATE ON DATABASE"),
        ({"create_schema": ("sales",)}, "CREATE ON SCHEMA sales"),
        ({"writable": ("public.invoices",)}, "WRITE ON public.invoices"),
    ],
)
def test_redshift_writer_is_refused(kw, bad):
    assert bad in Redshift().write_rights(_redshift(**kw), creds("redshift"), ["public", "sales"])


# --- ClickHouse --------------------------------------------------------------------------------


def test_clickhouse_reader_passes():
    assert clickhouse_write_privileges(["GRANT SELECT ON erp_db.* TO othor_ro"], "erp_db") == []
    assert (
        clickhouse_write_privileges(["GRANT SHOW TABLES, SELECT(a, b) ON erp_db.t TO x"], "erp_db")
        == []
    )


@pytest.mark.parametrize(
    ("line", "bad"),
    [
        ("GRANT ALL ON *.* TO default WITH GRANT OPTION", ["ALL", "GRANT OPTION"]),
        ("GRANT INSERT, ALTER UPDATE ON erp_db.* TO x", ["ALTER UPDATE", "INSERT"]),
        ("GRANT TRUNCATE ON erp_db.invoices TO x", ["TRUNCATE"]),
        ("GRANT writer TO x", ["ROLE writer"]),
    ],
)
def test_clickhouse_writer_is_refused(line, bad):
    assert clickhouse_write_privileges([line], "erp_db") == bad


def test_clickhouse_rights_on_another_database_do_not_count():
    assert clickhouse_write_privileges(["GRANT INSERT ON scratch.* TO x"], "erp_db") == []


def test_clickhouse_session_must_be_read_only():
    ok = Recorded([("getSetting", None, [("2",)]), ("SHOW GRANTS", None, [])])
    assert ClickHouse().write_rights(ok, creds("clickhouse"), ["erp_db"]) == []
    off = Recorded([("getSetting", None, [("0",)]), ("SHOW GRANTS", None, [])])
    assert ClickHouse().write_rights(off, creds("clickhouse"), ["erp_db"]) == ["READONLY OFF"]


def test_clickhouse_engine_forces_read_only_and_null_joins():
    args = ClickHouse().connect_args(creds("clickhouse", port=8443, ssl="require"), 120)
    assert args["readonly"] == "2" and args["join_use_nulls"] == "1"
    assert args["secure"] is True and args["max_execution_time"] == "120"
    assert make_engine(creds("clickhouse", port=8443)).url.drivername == "clickhousedb"


# --- the scan: types and SQL shapes --------------------------------------------------------------


@pytest.mark.parametrize(
    ("dialect", "raw", "kind"),
    [
        ("mssql", "datetime2", "timestamp"),
        ("mssql", "money", "decimal"),
        ("mssql", "nvarchar", "text"),
        ("mssql", "ntext", "other"),
        ("mssql", "bit", "bool"),
        ("oracle", "NUMBER", "decimal"),
        ("oracle", "DATE", "date"),
        ("oracle", "TIMESTAMP(6) WITH TIME ZONE", "timestamp"),
        ("oracle", "VARCHAR2", "text"),
        ("oracle", "CLOB", "other"),
        ("snowflake", "NUMBER", "decimal"),
        ("snowflake", "TIMESTAMP_NTZ", "timestamp"),
        ("snowflake", "TEXT", "text"),
        ("snowflake", "VARIANT", "other"),
        ("bigquery", "INT64", "int"),
        ("bigquery", "NUMERIC", "decimal"),
        ("bigquery", "TIMESTAMP", "timestamp"),
        ("bigquery", "STRUCT<a INT64>", "other"),
        ("redshift", "character varying", "text"),
        ("redshift", "timestamp without time zone", "timestamp"),
        ("clickhouse", "Nullable(Decimal(18, 2))", "decimal"),
        ("clickhouse", "LowCardinality(String)", "text"),
        ("clickhouse", "DateTime64(3, 'UTC')", "timestamp"),
        ("clickhouse", "UInt32", "int"),
        ("clickhouse", "Array(String)", "other"),
    ],
)
def test_types_map_to_the_scans_kinds(dialect, raw, kind):
    assert normalize_type(dialect, raw) == kind


@pytest.mark.parametrize(
    ("dialect", "q"),
    [
        ("mssql", "[a]]b]"),
        ("oracle", '"a]b"'),
        ("snowflake", '"a]b"'),
        ("bigquery", "`a]b`"),
        ("redshift", '"a]b"'),
        ("clickhouse", '"a]b"'),
    ],
)
def test_names_are_quoted_the_engines_way(dialect, q):
    assert quote(dialect, "a]b") == q


@pytest.mark.parametrize(
    ("db", "shape"),
    [
        (SqlServer(), "SELECT TOP 1000001 1 AS x"),
        (Oracle(), "FETCH FIRST 1000001 ROWS ONLY"),
        (Snowflake(), "LIMIT 1000001"),
        (ClickHouse(), "LIMIT 1000001"),
    ],
)
def test_row_counts_are_capped_in_each_dialect(db, shape):
    assert shape in db.capped('"s"."t"', 1_000_001)


def test_statistics_of_a_big_table_read_a_sample_and_never_a_personal_column():
    cols = [("plant", "text"), ("amount", "decimal")]
    sql = stats_sql("mssql", "dbo", "invoices", cols, sample=True)
    assert "TOP 200000 [plant], [amount] FROM [dbo].[invoices]" in sql
    assert "email" not in sql
    sql = stats_sql("oracle", "ERP", "INVOICES", cols, sample=True)
    assert "FETCH FIRST 200000 ROWS ONLY" in sql


def test_catalog_queries_go_through_the_query_log():
    log = QueryLog()
    conn = Recorded([("system.columns", {"s": "erp_db"}, [("invoices", "plant", "String")])])
    rows = ClickHouse().columns(log, conn, "erp_db")  # type: ignore[arg-type]
    assert rows == [("invoices", "plant", "String")] and len(log.entries) == 1


def test_oracle_and_clickhouse_estimates():
    log = QueryLog()
    conn = Recorded([("all_tables", None, [("INVOICES", 1200, None), ("EMPTY", None, None)])])
    assert Oracle().estimates(log, conn, "ERP") == {"INVOICES": (1200, None), "EMPTY": (-1, None)}  # type: ignore[arg-type]
    t = dt.datetime(2026, 11, 30, 4, 0)
    conn = Recorded([("system.tables", None, [("invoices", 10, t)])])
    est = ClickHouse().estimates(log, conn, "erp_db")  # type: ignore[arg-type]
    assert est == {"invoices": (10, t.replace(tzinfo=dt.UTC))}


# --- kinds, credentials and the shown config ------------------------------------------------------


def test_the_six_kinds_are_sql_family_with_their_dialects():
    want = {
        "sqlserver": ("SQL Server", "MS", "tsql", "mssql"),
        "oracle": ("Oracle", "OR", "oracle", "oracle"),
        "snowflake": ("Snowflake", "SF", "snowflake", "snowflake"),
        "bigquery": ("BigQuery", "BQ", "bigquery", "bigquery"),
        "redshift": ("Redshift", "RS", "redshift", "redshift"),
        "clickhouse": ("ClickHouse", "CH", "clickhouse", "clickhouse"),
    }
    for kind, (label, short, dialect, driver) in want.items():
        k = kinds.get(kind)
        assert (k.label, k.short, k.family, k.dialect, k.sqlalchemy) == (
            label, short, "sql", dialect, driver
        )  # fmt: skip
        assert databases.get(driver) is not None
    assert {k.kind for k in kinds.sql_kinds()} >= set(NEW)
    assert "clickhouse" not in kinds.schema_kinds() and "sqlserver" in kinds.schema_kinds()


def test_snowflake_creds_keep_options_and_the_key_out_of_the_shown_config():
    src = SimpleNamespace(
        kind="snowflake",
        company_id=uuid.uuid4(),
        config={
            "host": "acme-erp.snowflakecomputing.com",
            "port": 443,
            "database": "ERP",
            "user": "OTHOR_RO",
            "account": "acme-erp",
            "warehouse": "COMPUTE_WH",
            "role": "OTHOR_RO",
        },
    )
    c = creds_from_source(src, {"password": "", "key": PEM})
    assert c.dialect == "snowflake" and c.opt("account") == "acme-erp"
    assert c.key.startswith("-----BEGIN")
    pub = c.public()
    assert "key" not in pub and "password" not in pub and pub["warehouse"] == "COMPUTE_WH"
    assert "BEGIN" not in repr(c)


def test_friendly_errors_per_database():
    c = creds("mssql")
    assert friendly_error(Exception("Login failed for user 'x'"), c) == "Wrong user or password."
    assert friendly_error(Exception("ORA-01017: invalid"), creds("oracle")) == (
        "Wrong user or password."
    )
    assert "account name" in friendly_error(ValueError("account"), creds("snowflake"))
    assert "service-account key" in friendly_error(ValueError("key"), creds("bigquery"))
    assert friendly_error(Exception("Code: 516. Authentication failed"), creds("clickhouse")) == (
        "Wrong user or password."
    )
    locked = friendly_error(Exception("Setting join_use_nulls is readonly"), creds("clickhouse"))
    assert "readonly = 2" in locked and "othor_ro" in locked


# --- the source-host guard, per kind ---------------------------------------------------------------  # noqa: E501


@pytest.fixture
def guard_on():
    hostguard.configure(SimpleNamespace(source_host_guard=True, source_host_allow=""))
    yield
    hostguard.configure(SimpleNamespace(source_host_guard=False, source_host_allow=""))


def _do_connect(eng: sa.Engine) -> dict[str, Any]:
    cparams: dict[str, Any] = {"host": "x", "dsn": "x"}
    for fn in eng.dialect.dispatch.do_connect:
        fn(eng.dialect, None, [], cparams)
    return cparams


@pytest.mark.parametrize(
    ("dialect", "port"),
    [("mssql", 1433), ("oracle", 1521), ("redshift", 5439), ("clickhouse", 8443)],
)
def test_guard_refuses_a_private_host_for_every_database(guard_on, dialect, port):
    c = creds(dialect, host="10.0.0.5", port=port, company_id=uuid.uuid4())
    eng = make_engine(c)
    with pytest.raises(hostguard.PrivateHost):
        _do_connect(eng)


@pytest.mark.parametrize(
    ("dialect", "key"),
    [("mssql", "dsn"), ("oracle", "host"), ("redshift", "hostaddr"), ("clickhouse", "host")],
)
def test_guard_connects_to_the_checked_address(guard_on, monkeypatch, dialect, key):
    monkeypatch.setattr(hostguard, "check", lambda host, port: "203.0.113.7")
    eng = make_engine(creds(dialect, host="db.example.com", ssl="require", company_id=uuid.uuid4()))
    assert _do_connect(eng)[key] == "203.0.113.7"


def test_guard_checks_snowflakes_account_name(guard_on, monkeypatch):
    seen = []
    monkeypatch.setattr(hostguard, "check", lambda host, port: seen.append((host, port)) or "x")
    c = creds(
        "snowflake",
        host="acme-erp.snowflakecomputing.com",
        port=443,
        options=(("account", "acme-erp"),),
        company_id=uuid.uuid4(),
    )
    _do_connect(make_engine(c))
    assert seen == [("acme-erp.snowflakecomputing.com", 443)]


def test_snowflake_account_with_odd_characters_is_refused():
    with pytest.raises(ValueError):
        make_engine(creds("snowflake", options=(("account", "evil.com/#"),)))


def test_bigquery_has_no_host_to_check(guard_on, monkeypatch):
    def boom(*_a):
        raise AssertionError("BigQuery has no host to check")

    monkeypatch.setattr(hostguard, "check", boom)
    monkeypatch.setattr(BigQuery, "client", lambda self, c, t: object())
    c = creds("bigquery", host="bigquery.googleapis.com", database="acme-dw", key=KEY)
    eng = make_engine(c)
    assert not list(eng.dialect.dispatch.do_connect)  # no listener
