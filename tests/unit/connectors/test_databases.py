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
from othor.connectors.sql import databases, hostguard, scan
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
from othor.connectors.sql.scan import check_connection, normalize_type, quote, stats_sql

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


def _mssql(server_roles=(), db_roles=(), db_perms=(), writable=(), columns=()):
    return Recorded(
        [
            *[("IS_SRVROLEMEMBER", {"r": r}, [(1 if r in server_roles else 0,)])
              for r in databases.MSSQL_SERVER_ROLES],
            *[("IS_ROLEMEMBER", {"r": r}, [(1 if r in db_roles else 0,)])
              for r in databases.MSSQL_DB_ROLES],
            *[("'DATABASE'", {"p": p}, [(1 if p in db_perms else 0,)])
              for p in databases.MSSQL_DB_PERMS],
            ("sys.columns", None, [(t,) for t in columns]),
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
        ({"columns": ("dbo.invoices",)}, "WRITE ON dbo.invoices"),  # UPDATE on one column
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
            ("all_col_privs", None, [("ERP", "ORDERS", "UPDATE")]),  # on one column
            ("user_tables", None, [(0,)]),
        ]
    )
    assert sorted(Oracle().write_rights(conn, creds("oracle"), ["ERP"])) == [
        "DELETE ON ERP.ITEMS",
        "UPDATE ON ERP.ORDERS",
    ]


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
    assert snowflake_write_privileges("OTHOR_RO", lambda r, _k: READER.get(r.upper(), [])) == []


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
    assert bad in snowflake_write_privileges(role, lambda r, _k: grants.get(r.upper(), []))


def test_clickhouse_reads_a_quoted_name_and_refuses_a_line_it_cant_read():
    grants = ["GRANT INSERT(amount) ON `my db`.`invoices` TO othor_ro"]
    assert databases.clickhouse_write_privileges(grants, "my db") == ["INSERT"]
    assert databases.clickhouse_write_privileges(["GRANT SELECT ON `my db`.* TO r"], "my db") == []
    assert databases.clickhouse_write_privileges(["GRANT (something new)"], "erp") != []


def test_snowflake_writer_is_refused_through_a_database_role():
    keys = ["privilege", "granted_on", "name"]
    conn = Recorded(
        [
            ("CURRENT_ROLE()", None, [("OTHOR_RO",)]),
            (
                'SHOW GRANTS TO ROLE "OTHOR_RO"',
                None,
                _Result([("USAGE", "DATABASE_ROLE", 'ERP."Writers"')], keys),
            ),
            (
                'SHOW GRANTS TO DATABASE ROLE ERP."Writers"',
                None,
                _Result([("INSERT", "TABLE", "ERP.PUBLIC.INVOICES")], keys),
            ),
        ]
    )
    bad = Snowflake().write_rights(conn, creds("snowflake"), [])
    assert bad == ["INSERT ON TABLE ERP.PUBLIC.INVOICES"]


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


def test_bigquery_asks_every_table_not_the_first_fifty():
    rights = {f"p.sales.t{i:04}": ["bigquery.tables.getData"] for i in range(450)}
    rights["p.sales.t0449"] = ["bigquery.tables.updateData"]  # granted on this one table
    bq = FakeBigQuery(rights)
    assert bigquery_write_rights(bq, "p", ["sales"]) == [
        "bigquery.tables.updateData ON sales.t0449"
    ]
    assert len(bq.tested) == 450


def test_bigquery_stops_early_when_a_dataset_grant_shows_on_every_table():
    bq = FakeBigQuery({f"p.sales.t{i:04}": ["bigquery.tables.delete"] for i in range(1000)})
    assert "bigquery.tables.delete ON sales.t0000" in bigquery_write_rights(bq, "p", ["sales"])
    assert len(bq.tested) == databases.BIGQUERY_CHECK_BATCH


def test_bigquery_a_table_dropped_during_the_check_is_passed_over_and_an_error_is_not():
    from google.api_core.exceptions import Forbidden, NotFound

    class Failing(FakeBigQuery):
        error: Exception = NotFound("gone")

        def test_iam_permissions(self, table: str, perms: list[str]) -> dict[str, Any]:
            if table.endswith("gone"):
                raise self.error
            return super().test_iam_permissions(table, perms)

    bq = Failing({"p.sales.gone": [], "p.sales.kept": ["bigquery.tables.getData"]})
    assert bigquery_write_rights(bq, "p", ["sales"]) == []
    bq.error = Forbidden("no")
    with pytest.raises(Forbidden):  # unanswered isn't read-only: the connection test fails
        bigquery_write_rights(bq, "p", ["sales"])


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


def _key(**kw: Any) -> str:
    return json.dumps({**json.loads(KEY), **kw})


@pytest.mark.parametrize(
    "extra",
    [
        {"token_uri": "http://169.254.169.254/latest/api/token"},
        {"token_uri": "https://attacker.example/token"},
        {"token_uri": "https://oauth2.googleapis.com.attacker.example/token"},
        {"token_uri": "https://oauth2.googleapis.com@attacker.example/token"},
        {"token_uri": "http://oauth2.googleapis.com/token"},
        {"token_uri": ["https://oauth2.googleapis.com/token"]},
        {"universe_domain": "attacker.example"},
        {"universe_domain": "googleapis.com/@attacker.example"},
    ],
)
def test_bigquery_key_that_names_another_address_is_refused(extra):
    with pytest.raises(databases.NotGoogle):
        databases.service_account(_key(**extra))
    # a key stored before this check is read the same way on every connection
    c = creds("bigquery", database="acme-dw", key=_key(**extra))
    with pytest.raises(databases.NotGoogle) as e:
        make_engine(c)
    assert friendly_error(e.value, c) == databases.NOT_GOOGLE
    check = check_connection(c)  # said on the source, not a failed job
    assert (check.ok, check.message) == (False, databases.NOT_GOOGLE)


@pytest.mark.parametrize(
    "uri", [None, "", *sorted(databases.GOOGLE_TOKEN_URIS)], ids=lambda u: str(u)[-12:]
)
def test_bigquery_key_with_googles_own_addresses_uses_todays(uri):
    extra: dict[str, Any] = {} if uri is None else {"token_uri": uri}
    info = databases.service_account(
        _key(**extra, auth_uri="https://attacker.example", quota_project_id="x")
    )
    assert info["token_uri"] == "https://oauth2.googleapis.com/token"
    assert info["universe_domain"] == "googleapis.com"
    assert "auth_uri" not in info and "quota_project_id" not in info


def test_bigquery_client_signs_in_and_reads_at_google_only():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    pem = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        .decode()
    )
    key = _key(private_key=pem, token_uri="https://accounts.google.com/o/oauth2/token")
    client = BigQuery().client(creds("bigquery", database="acme-dw", key=key), 20)
    asked: list[str] = []

    def transport(url: str, **_kw: Any) -> Any:
        asked.append(url)
        body = json.dumps({"access_token": "t", "expires_in": 3600}).encode()
        return SimpleNamespace(status=200, headers={}, data=body)

    client._credentials.refresh(transport)
    assert asked == ["https://oauth2.googleapis.com/token"]
    assert client._connection.API_BASE_URL == "https://bigquery.googleapis.com"


# --- Redshift ----------------------------------------------------------------------------------

GRANT_KEYS = ["database_name", "schema_name", "object_name", "object_type", "privilege_type"]


def _redshift(
    superuser=False,
    create_db=False,
    create_schema=(),
    writable=(),
    alter_schema=(),
    grants=(),
    role_grants=None,
    system=(),
):
    """`grants`: SHOW GRANTS rows of the user; `role_grants`: role → (roles in it, its rows)."""
    roles = role_grants or {}
    return Recorded(
        [
            ("usesuper", None, [(superuser, False)]),
            ("has_database_privilege", None, [(create_db,)]),
            *[("'CREATE'", {"s": s}, [(s in create_schema,)]) for s in ("public", "sales")],
            *[("'ALTER'", {"s": s}, [(s in alter_schema,)]) for s in ("public", "sales")],
            *[("has_schema_privilege(:s, 'DROP')", {"s": s}, [(False,)]) for s in ("public", "sales")],  # noqa: E501
            ("pg_class", None, [(t,) for t in writable]),
            ("SELECT current_user", None, [("othor_ro",)]),
            *[(f'SHOW GRANTS FOR ROLE "{r}"', None, _Result(list(g), GRANT_KEYS))
              for r, (_in, g) in roles.items()],
            ('SHOW GRANTS FOR "othor_ro"', None, _Result(list(grants), GRANT_KEYS)),
            ("svv_user_grants", None, _Result(
                [("othor_ro", r) for r in list(roles)[:1]] + [("someone", "loader")],
                ["user_name", "role_name"])),
            ("svv_role_grants", None, _Result(
                [(r, x) for r, (inside, _g) in roles.items() for x in inside],
                ["role_name", "granted_role_name"])),
            ("svv_system_privileges", None, _Result(
                [(p, n, "user" if n == "othor_ro" else "role") for p, n in system],
                ["system_privilege", "identity_name", "identity_type"])),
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


READ_GRANTS = [
    ("erp_db", None, None, "DATABASE", "TEMP"),
    ("erp_db", "sales", None, "SCHEMA", "USAGE"),
    ("erp_db", "sales", "invoices", "TABLE", "SELECT"),
    ("other_db", "sales", "invoices", "TABLE", "TRUNCATE"),  # another database
    ("erp_db", "scratch", "notes", "TABLE", "TRUNCATE"),  # a schema that isn't read
]


def test_redshift_reading_grants_pass():
    conn = _redshift(grants=READ_GRANTS, role_grants={"reader": ([], READ_GRANTS)})
    assert Redshift().write_rights(conn, creds("redshift"), ["public", "sales"]) == []


@pytest.mark.parametrize(
    ("kw", "bad"),
    [
        ({"alter_schema": ("sales",)}, "ALTER ON SCHEMA sales"),
        # has_table_privilege can't be asked about these two
        (
            {"grants": [("erp_db", "sales", "invoices", "TABLE", "TRUNCATE")]},
            "TRUNCATE ON sales.invoices",
        ),
        (
            {"grants": [("erp_db", "sales", "invoices", "TABLE", "ALTER")]},
            "ALTER ON sales.invoices",
        ),
        # granted for every table of the schema or the database
        ({"grants": [("erp_db", "sales", None, "SCHEMA", "TRUNCATE")]}, "TRUNCATE ON sales"),
        ({"grants": [("erp_db", None, None, "DATABASE", "ALTER")]}, "ALTER ON DATABASE"),
        # through a role, and a role inside it
        (
            {
                "role_grants": {
                    "reader": (["loader"], []),
                    "loader": ([], [("erp_db", "sales", "items", "TABLE", "TRUNCATE")]),
                }
            },
            "TRUNCATE ON sales.items",
        ),
        (
            {"role_grants": {"reader": ([], [])}, "system": [("TRUNCATE TABLE", "reader")]},
            "TRUNCATE TABLE (ROLE reader)",
        ),
        # granted to the login itself, which holds no role
        ({"system": [("DROP TABLE", "othor_ro")]}, "DROP TABLE (USER othor_ro)"),
    ],
)
def test_redshift_alter_and_truncate_are_refused(kw, bad):
    conn = _redshift(**kw)
    assert Redshift().write_rights(conn, creds("redshift"), ["public", "sales"]) == [bad]


def test_redshift_a_role_the_login_does_not_hold_is_not_counted():
    conn = _redshift(
        role_grants={"reader": ([], [])},
        system=[("ALTER TABLE", "sys:superuser"), ("ACCESS SYSTEM TABLE", "reader")],
    )
    assert Redshift().write_rights(conn, creds("redshift"), ["sales"]) == []


def test_redshift_asks_about_drop_ownership_and_views():
    conn = _redshift()
    Redshift().write_rights(conn, creds("redshift"), ["sales"])
    sql = next(q for q in conn.ran if "pg_class" in q)
    for p in ("INSERT", "UPDATE", "DELETE", "DROP"):
        assert f"'{p}')" in sql
    assert "TRUNCATE" not in sql and "ALTER" not in sql  # not values Redshift takes there
    assert "relowner" in sql and "'v'" in sql and "'m'" in sql


def test_redshift_refuses_a_login_whose_grants_cannot_be_read():
    class Old(Recorded):
        rolled = 0

        def exec_driver_sql(self, sql: str, params: Any = None) -> _Result:
            if "SHOW GRANTS" in sql or "svv_" in sql:
                raise sa.exc.ProgrammingError(sql, {}, Exception("syntax error"))
            return super().exec_driver_sql(sql, params)

        def rollback(self) -> None:
            self.rolled += 1

    conn = Old(_redshift().answers)
    assert Redshift().write_rights(conn, creds("redshift"), ["public", "sales"]) == [
        databases.RIGHTS_UNREAD
    ]
    assert conn.rolled  # the failed statement's transaction is ended before the next
    conn = Old(_redshift(writable=("public.invoices",)).answers)
    got = Redshift().write_rights(conn, creds("redshift"), ["public", "sales"])
    assert got and databases.RIGHTS_UNREAD not in got  # a write right found is what is said


@pytest.mark.parametrize(
    "bad,said", [([databases.RIGHTS_UNREAD], scan.UNREAD), (["WRITE ON x"], scan.REFUSED)]
)
def test_the_connection_test_says_which_refusal_it_is(monkeypatch, bad, said):
    eng = sa.create_engine("sqlite://")
    monkeypatch.setattr(scan, "make_engine", lambda c: eng)
    monkeypatch.setattr(scan, "schemas_to_read", lambda conn, c: ("public",))
    monkeypatch.setattr(Redshift, "write_rights", lambda self, conn, c, schemas: bad)
    got = scan.check_connection(creds("redshift"))
    assert not got.ok and got.message == said


def test_redshift_transactions_are_read_only():
    import psycopg

    raw = psycopg.Connection.__new__(psycopg.Connection)
    ran: list[str] = []

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def execute(self, sql: str) -> None:
            ran.append(sql)

    conn = SimpleNamespace(cursor=Cur, commit=lambda: ran.append("commit"), read_only=None)
    eng = make_engine(creds("redshift", port=5439))
    for fn in eng.pool.dispatch.connect:
        if fn.__module__ == "othor.connectors.sql.databases":
            fn(conn, None)
    assert ran == ["SET statement_timeout TO 120000", "commit"] and conn.read_only is True
    # what psycopg sends for a connection so marked
    raw._begin_statement, raw._isolation_level, raw._deferrable = b"", None, None
    raw._read_only = True
    assert raw._get_tx_start_command() == b"BEGIN READ ONLY"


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
        ("GRANT SELECT, UPDATE ON erp_db.* TO x", ["UPDATE"]),
        ("GRANT DELETE ON erp_db.orders TO x", ["DELETE"]),
        ("GRANT TRUNCATE ON erp_db.invoices TO x", ["TRUNCATE"]),
        ("GRANT writer TO x", ["ROLE writer"]),
        ("GRANT CURRENT GRANTS(INSERT) TO reader", ["UNREADABLE GRANT"]),
        ("GRANT CURRENT GRANTS(INSERT ON erp_db.*) TO reader", ["UNREADABLE GRANT"]),
        ("GRANT `role(1)` TO reader", ["UNREADABLE GRANT"]),
        ("GRANT SELECT ON a.b.c TO reader", ["UNREADABLE GRANT"]),
        ("GRANT INSERT ON erp_db.*, SELECT ON other.* TO reader", ["UNREADABLE GRANT"]),
        (
            "GRANT SELECT ON erp_db.* TO reader; GRANT INSERT ON erp_db.* TO reader",
            ["UNREADABLE GRANT"],
        ),
        (
            "GRANT SELECT ON erp_db.* TO reader\nGRANT INSERT ON erp_db.* TO reader",
            ["UNREADABLE GRANT"],
        ),
        ("GRANT ON erp_db.* TO reader", ["UNREADABLE GRANT"]),
        ("GRANT ALL ON *.*", ["UNREADABLE GRANT"]),
        ("GRANT", ["UNREADABLE GRANT"]),
        ("GRANT (a) ON erp_db.* TO x", ["UNREADABLE GRANT"]),
        ("GRANT SELECT(a, (b)) ON erp_db.t TO x", ["UNREADABLE GRANT"]),
    ],
)
def test_clickhouse_writer_is_refused(line, bad):
    assert clickhouse_write_privileges([line], "erp_db") == bad


def test_clickhouse_quoted_database_identifiers():
    assert clickhouse_write_privileges(["GRANT INSERT ON `my.db`.* TO reader"], "my.db") == [
        "INSERT"
    ]
    assert clickhouse_write_privileges(['GRANT INSERT ON "my.db".* TO reader'], "my.db") == [
        "INSERT"
    ]
    assert clickhouse_write_privileges(["GRANT INSERT ON `a``b`.* TO reader"], "a`b") == ["INSERT"]
    assert clickhouse_write_privileges(["GRANT INSERT ON `my.db`.* TO reader"], "my") == []
    assert clickhouse_write_privileges(["GRANT SELECT ON `my.db`.* TO reader"], "my.db") == []


def test_clickhouse_rights_on_another_database_do_not_count():
    assert clickhouse_write_privileges(["GRANT INSERT ON scratch.* TO x"], "erp_db") == []
    assert clickhouse_write_privileges(["REVOKE INSERT ON erp_db.* FROM x"], "erp_db") == []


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
    [("redshift", "hostaddr"), ("clickhouse", "host")],
)
def test_guard_connects_to_the_checked_address(guard_on, monkeypatch, dialect, key):
    monkeypatch.setattr(hostguard, "check", lambda host, port: "203.0.113.7")
    eng = make_engine(creds(dialect, host="db.example.com", ssl="require", company_id=uuid.uuid4()))
    assert _do_connect(eng)[key] == "203.0.113.7"


def test_guarded_clickhouse_never_follows_a_redirect(guard_on, monkeypatch):
    """A server at a checked address could answer "look over there": nobody checked there."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    asked: list[str] = []

    def serve(location: str | None) -> HTTPServer:
        class H(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                asked.append("moved" if location is None else "first")
                self.send_response(303 if location else 200)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST

            def log_message(self, *a: Any) -> None:
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    inside = serve(None)
    outside = serve(f"http://127.0.0.1:{inside.server_port}/internal")
    monkeypatch.setattr(hostguard, "check", lambda host, port: "127.0.0.1")
    try:
        c = creds(
            "clickhouse", host="ch.example.com", port=outside.server_port, ssl="disable",
            company_id=uuid.uuid4(),
        )  # fmt: skip
        with pytest.raises(sa.exc.DBAPIError), make_engine(c).connect():
            pass
    finally:
        for srv in (inside, outside):
            srv.shutdown()
            srv.server_close()
    assert asked and set(asked) == {"first"}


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


def test_clickhouse_never_uses_orjson():
    """0.61.19: orjson has open flaws and no fixed release."""
    from clickhouse_connect import json_impl

    from othor.connectors.sql.engine import SqlCreds

    json_impl.set_json_library("orjson")
    c = SqlCreds("clickhouse", "h", 8443, "d", "u", "p")
    ClickHouse().engine(c, 5)
    assert json_impl.any_to_json is json_impl._pyjson_to_json
