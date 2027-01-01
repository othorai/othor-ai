# SPDX-License-Identifier: Apache-2.0
"""Connectors Set 1 (C1, owner 1 Dec 2026): SQL Server, Oracle, Snowflake, BigQuery, Redshift and
ClickHouse, read in place the way PostgreSQL and MySQL are (docs/05, non-negotiable 3).

One class per database holds what differs: the driver and its read-only session, the host the
source-host guard checks, the catalog queries a scan reads (names, types and row estimates; never
rows), and the read-only check. Everything else (the statistics query, personal columns, the
query log's guard, classification) is the shared path in `scan.py` and `query_log.py`.

The read-only check, per database (a login that can change data is refused, REFUSED):
- SQL Server: fixed server roles, database roles, database-level permissions and per-object
  INSERT, UPDATE, DELETE and ALTER from HAS_PERMS_BY_NAME, which counts every role and group.
- Oracle: SESSION_PRIVS (every system privilege the session holds, through roles too) against
  a read-only list; object grants other than SELECT or READ on the schemas read (ALL_TAB_PRIVS,
  to the user, PUBLIC or an enabled role); and any table the login owns.
- Snowflake: the current role and every role it inherits (SHOW GRANTS TO ROLE, walked); any
  right on data other than USAGE, SELECT, REFERENCES, MONITOR or READ; secondary roles off.
- BigQuery: the session's token carries only the bigquery.readonly scope; and every table's
  effective rights (tables.testIamPermissions, which includes dataset and project grants) may
  not include changing data, the table or its access.
- Redshift: every transaction is BEGIN READ ONLY; superuser and create-database flags; CREATE on
  the database; CREATE, ALTER or DROP on a schema read; INSERT, UPDATE, DELETE or DROP on, or
  ownership of, any table, view or materialized view read; and ALTER and TRUNCATE, which
  has_table_privilege can't be asked about, from SHOW GRANTS for the user and its roles.
- ClickHouse: every session runs with readonly=2 (no writes, whatever the user's rights; a
  user created with readonly = 2 keeps it, one with readonly = 1 is asked to change to 2, as it
  can't set the session's join_use_nulls and time limit), and
  SHOW GRANTS may hold only reading rights on the database: any other right, or a granted role
  whose rights aren't listed, is refused, as for MySQL.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa

from othor.connectors.sql import hostguard

if TYPE_CHECKING:
    from othor.connectors.sql.engine import SqlCreds
    from othor.connectors.sql.query_log import QueryLog

log = logging.getLogger(__name__)
Estimate = tuple[int, dt.datetime | None]


def _utc(v: Any) -> dt.datetime | None:
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.UTC)
    return None


def _strip(t: str) -> str:
    """A ClickHouse or Oracle type without its wrappers and sizes: Nullable(Decimal(18, 2)) →
    decimal; TIMESTAMP(6) WITH TIME ZONE → timestamp with time zone."""
    t = t.strip()
    while True:
        m = re.fullmatch(r"(?i)(Nullable|LowCardinality)\((.*)\)", t)
        if not m:
            break
        t = m.group(2).strip()
    return re.sub(r"\(.*?\)", "", t).strip().lower()


class Database:
    """A database Othor AI reads in place; the base holds the shared defaults."""

    key = ""  # SqlCreds.dialect
    default_port = 0
    quote_open, quote_close = '"', '"'
    one_database = False  # the scan reads the database named in the form (MySQL-like)
    sample_rows = 200_000
    types: dict[str, str] = {}  # noqa: RUF012
    ping_sql = "SELECT 1"

    # --- connection ---------------------------------------------------------------------------

    def host(self, c: SqlCreds) -> str:
        """The host the source-host guard checks (a cloud warehouse: its public name)."""
        return c.host

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        raise NotImplementedError

    def guard(self, eng: sa.Engine, c: SqlCreds) -> None:
        """Check the host again on every connection and connect to the checked address."""

        @sa.event.listens_for(eng, "do_connect")
        def _guard(_d: Any, _rec: Any, _cargs: Any, cparams: dict[str, Any]) -> None:
            addr = hostguard.check(self.host(c), c.port)
            self.pin(cparams, c, addr)

    def pin(self, cparams: dict[str, Any], c: SqlCreds, addr: str) -> None:
        """Point the driver at the checked address, keeping the name where TLS checks it."""

    # --- SQL shapes ---------------------------------------------------------------------------

    def quote(self, name: str) -> str:
        close = self.quote_close
        return self.quote_open + name.replace(close, close + close) + close

    def kind(self, data_type: str) -> str:
        return self.types.get(_strip(data_type), "other")

    def capped(self, src: str, n: int) -> str:
        """count(*) of at most n rows."""
        return f"SELECT count(*) FROM (SELECT 1 AS x FROM {src} LIMIT {n}) s"  # noqa: S608

    def sample(self, src: str, names: str) -> str:
        """The statistics' source for a big table: its first rows (as MySQL's)."""
        return f"(SELECT {names} FROM {src} LIMIT {self.sample_rows}) s"  # noqa: S608

    # --- catalog ------------------------------------------------------------------------------

    def schemas(self, conn: sa.Connection, c: SqlCreds) -> tuple[str, ...]:
        if self.one_database:
            return (c.database,)
        if c.schemas:
            return c.schemas
        return self.visible_schemas(conn, c)

    def visible_schemas(self, conn: sa.Connection, c: SqlCreds) -> tuple[str, ...]:
        rows = conn.execute(
            sa.text(
                "SELECT DISTINCT table_schema FROM information_schema.tables "
                "WHERE table_schema NOT IN :sys ORDER BY table_schema"
            ).bindparams(sa.bindparam("sys", expanding=True)),
            {"sys": list(self.system_schemas)},
        ).all()
        return tuple(str(r[0]) for r in rows)

    system_schemas: tuple[str, ...] = ("information_schema", "INFORMATION_SCHEMA")

    def columns(self, log: QueryLog, conn: sa.Connection, schema: str) -> list[Any]:
        """(table, column, type) rows of one schema, in table then column order."""
        return log.run(
            conn,
            "SELECT c.table_name, c.column_name, c.data_type FROM information_schema.columns c "
            "JOIN information_schema.tables t ON t.table_schema = c.table_schema "
            "AND t.table_name = c.table_name "
            "WHERE c.table_schema = :s AND t.table_type IN ('BASE TABLE', 'VIEW') "
            "ORDER BY c.table_name, c.ordinal_position",
            {"s": schema},
        )

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        return {}

    def table_count(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> int:
        return int(
            conn.execute(
                sa.text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema IN :s AND table_type IN ('BASE TABLE', 'VIEW')"
                ).bindparams(sa.bindparam("s", expanding=True)),
                {"s": list(schemas) or [""]},
            ).scalar_one()
        )

    # --- read-only ----------------------------------------------------------------------------

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        """What lets this login change data. Empty = read-only."""
        raise NotImplementedError

    def error(self, text: str, c: SqlCreds) -> str | None:
        """A database's own wording for a common failure, in plain words; None = the shared."""
        return None


# =============================================================================================
# SQL Server (python-tds: pure Python, no ODBC driver in the image)

MSSQL_SERVER_ROLES = (
    "sysadmin",
    "serveradmin",
    "securityadmin",
    "setupadmin",
    "dbcreator",
    "bulkadmin",
    "diskadmin",
)
MSSQL_DB_ROLES = (
    "db_owner",
    "db_datawriter",
    "db_ddladmin",
    "db_securityadmin",
    "db_accessadmin",
    "db_backupoperator",
)
MSSQL_DB_PERMS = ("CONTROL", "ALTER", "INSERT", "UPDATE", "DELETE", "CREATE TABLE", "EXECUTE")
MSSQL_OBJECT_PERMS = ("INSERT", "UPDATE", "DELETE", "ALTER")
MSSQL_COLUMN_PERMS = ("UPDATE",)  # the one write right SQL Server grants on columns


class SqlServer(Database):
    key = "mssql"
    default_port = 1433
    quote_open, quote_close = "[", "]"
    system_schemas = ("sys", "INFORMATION_SCHEMA", "guest")
    types = {  # noqa: RUF012
        "tinyint": "int",
        "smallint": "int",
        "int": "int",
        "bigint": "int",
        "decimal": "decimal",
        "numeric": "decimal",
        "money": "decimal",
        "smallmoney": "decimal",
        "float": "float",
        "real": "float",
        "date": "date",
        "datetime": "timestamp",
        "datetime2": "timestamp",
        "smalldatetime": "timestamp",
        "datetimeoffset": "timestamp",
        "bit": "bool",
        "char": "text",
        "varchar": "text",
        "nchar": "text",
        "nvarchar": "text",
        "uniqueidentifier": "text",
        # text, ntext, xml, image: can't be counted distinct; "other"
    }

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        args: dict[str, Any] = {
            "login_timeout": 10,
            "timeout": timeout_s,
            "appname": "othor_ai",
            "disable_connect_retry": True,
        }
        if c.ssl != "disable":
            import certifi

            args["cafile"] = certifi.where()
            args["validate_host"] = c.ssl == "verify-ca"
        url = sa.URL.create(
            "mssql+pytds",
            username=c.user,
            password=c.password,
            host=c.host,
            port=c.port,
            database=c.database,
        )
        return sa.create_engine(url, connect_args=args, poolclass=sa.pool.NullPool)

    def guard(self, eng: sa.Engine, c: SqlCreds) -> None:
        hostguard.watch(eng, c.host, c.port)  # a server may also send the driver elsewhere

    def capped(self, src: str, n: int) -> str:
        return f"SELECT count(*) FROM (SELECT TOP {n} 1 AS x FROM {src}) s"  # noqa: S608

    def sample(self, src: str, names: str) -> str:
        return f"(SELECT TOP {self.sample_rows} {names} FROM {src}) s"  # noqa: S608

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            "SELECT o.name, SUM(p.rows), MAX(o.modify_date) FROM sys.objects o "
            "JOIN sys.schemas s ON s.schema_id = o.schema_id "
            "JOIN sys.partitions p ON p.object_id = o.object_id AND p.index_id IN (0, 1) "
            "WHERE s.name = :s AND o.type = 'U' GROUP BY o.name",
            {"s": schema},
        )
        return {str(t): (int(n if n is not None else -1), _utc(u)) for t, n, u in rows}

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        bad: list[str] = []
        for role in MSSQL_SERVER_ROLES:
            if conn.execute(sa.text("SELECT IS_SRVROLEMEMBER(:r)"), {"r": role}).scalar() == 1:
                bad.append(role.upper())
        for role in MSSQL_DB_ROLES:
            if conn.execute(sa.text("SELECT IS_ROLEMEMBER(:r)"), {"r": role}).scalar() == 1:
                bad.append(role.upper())
        for perm in MSSQL_DB_PERMS:
            ok = conn.execute(
                sa.text("SELECT HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', :p)"), {"p": perm}
            ).scalar()
            if ok == 1:
                bad.append(f"{perm} ON DATABASE")
        if schemas:
            checks = " OR ".join(
                f"HAS_PERMS_BY_NAME(QUOTENAME(s.name) + '.' + QUOTENAME(o.name), 'OBJECT', "
                f"'{p}') = 1"
                for p in MSSQL_OBJECT_PERMS
            )
            writable = conn.execute(
                sa.text(
                    "SELECT TOP 5 s.name + '.' + o.name FROM sys.objects o "  # noqa: S608
                    "JOIN sys.schemas s ON s.schema_id = o.schema_id "
                    f"WHERE o.type IN ('U', 'V') AND s.name IN :schemas AND ({checks}) "
                    "ORDER BY 1"
                ).bindparams(sa.bindparam("schemas", expanding=True)),
                {"schemas": list(schemas)},
            ).scalars()
            bad += [f"WRITE ON {t}" for t in writable]
            # a right on some columns only: the check on the whole table answers no to it
            on_columns = " OR ".join(
                f"HAS_PERMS_BY_NAME(QUOTENAME(s.name) + '.' + QUOTENAME(o.name), 'OBJECT', "
                f"'{p}', QUOTENAME(k.name), 'COLUMN') = 1"
                for p in MSSQL_COLUMN_PERMS
            )
            parts = conn.execute(
                sa.text(
                    "SELECT DISTINCT TOP 5 s.name + '.' + o.name FROM sys.columns k "  # noqa: S608
                    "JOIN sys.objects o ON o.object_id = k.object_id "
                    "JOIN sys.schemas s ON s.schema_id = o.schema_id "
                    f"WHERE o.type IN ('U', 'V') AND s.name IN :schemas AND ({on_columns}) "
                    "ORDER BY 1"
                ).bindparams(sa.bindparam("schemas", expanding=True)),
                {"schemas": list(schemas)},
            ).scalars()
            bad += [f"WRITE ON {t}" for t in parts if f"WRITE ON {t}" not in bad]
        return bad

    def error(self, text: str, c: SqlCreds) -> str | None:
        if "login failed" in text:
            return "Wrong user or password."
        if "cannot open database" in text:
            return f"Database {c.database} wasn't found on {c.host}, or the user can't open it."
        if "openssl" in text or "certificate" in text or "encryption" in text:
            return "SSL setting doesn't match the server. Try another SSL option."
        return None


# =============================================================================================
# Oracle (python-oracledb in thin mode: no Instant Client in the image)

# system privileges that only read, or touch only the session
ORACLE_READ_PRIVS = frozenset(
    {
        "CREATE SESSION",
        "ALTER SESSION",
        "SET CONTAINER",
        "SELECT ANY TABLE",
        "READ ANY TABLE",
        "SELECT ANY DICTIONARY",
        "SELECT ANY SEQUENCE",
        "SELECT ANY TRANSACTION",
        "SELECT_CATALOG_ROLE",
        "UNLIMITED TABLESPACE",  # room to write, but no right to create anything with it
    }
)
ORACLE_WRITE_OBJECT = ("INSERT", "UPDATE", "DELETE", "ALTER", "INDEX", "REFERENCES")


def oracle_write_privileges(
    session_privs: Sequence[str], object_privs: Sequence[tuple[str, str]], owned: int
) -> list[str]:
    """What in Oracle's answers can change data. Empty = read-only."""
    bad = sorted({p.upper() for p in session_privs} - ORACLE_READ_PRIVS)
    bad += sorted(
        {f"{p.upper()} ON {t}" for t, p in object_privs if p.upper() in ORACLE_WRITE_OBJECT}
    )
    if owned:
        bad.append(f"OWNS {owned} TABLES")
    return bad


class Oracle(Database):
    key = "oracle"
    default_port = 1521
    ping_sql = "SELECT 1 FROM DUAL"
    types = {  # noqa: RUF012
        "number": "decimal",
        "integer": "int",
        "float": "float",
        "binary_float": "float",
        "binary_double": "float",
        "date": "date",  # an Oracle DATE carries a time; read as the business date it holds
        "timestamp": "timestamp",
        "timestamp with time zone": "timestamp",
        "timestamp with local time zone": "timestamp",
        "varchar2": "text",
        "nvarchar2": "text",
        "char": "text",
        "nchar": "text",
        # CLOB, BLOB, LONG, RAW: can't be counted distinct; "other"
    }

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        args: dict[str, Any] = {
            "host": c.host,
            "port": c.port,
            "service_name": c.database,
            "tcp_connect_timeout": 10,
            "program": "othor_ai",
        }
        if c.ssl != "disable":
            args["protocol"] = "tcps"
            args["ssl_server_dn_match"] = c.ssl == "verify-ca"
        url = sa.URL.create("oracle+oracledb", username=c.user, password=c.password)
        eng = sa.create_engine(url, connect_args=args, poolclass=sa.pool.NullPool)

        @sa.event.listens_for(eng, "connect")
        def _session(dbapi_conn: Any, _rec: Any) -> None:
            dbapi_conn.call_timeout = timeout_s * 1000  # every round trip, in ms

        return eng

    def guard(self, eng: sa.Engine, c: SqlCreds) -> None:
        hostguard.watch(eng, c.host, c.port)  # a listener may also send the driver elsewhere

    def capped(self, src: str, n: int) -> str:
        return f"SELECT count(*) FROM (SELECT 1 AS x FROM {src} FETCH FIRST {n} ROWS ONLY) s"  # noqa: S608

    def sample(self, src: str, names: str) -> str:
        return f"(SELECT {names} FROM {src} FETCH FIRST {self.sample_rows} ROWS ONLY) s"  # noqa: S608

    def visible_schemas(self, conn: sa.Connection, c: SqlCreds) -> tuple[str, ...]:
        rows = conn.execute(
            sa.text(
                "SELECT DISTINCT o.owner FROM all_objects o "
                "JOIN all_users u ON u.username = o.owner "
                "WHERE o.object_type IN ('TABLE', 'VIEW') AND u.oracle_maintained = 'N' "
                "ORDER BY o.owner"
            )
        ).all()
        return tuple(str(r[0]) for r in rows)

    def columns(self, log: QueryLog, conn: sa.Connection, schema: str) -> list[Any]:
        return log.run(
            conn,
            "SELECT c.table_name, c.column_name, c.data_type FROM all_tab_columns c "
            "JOIN all_objects o ON o.owner = c.owner AND o.object_name = c.table_name "
            "AND o.object_type IN ('TABLE', 'VIEW') "
            "WHERE c.owner = :s AND c.table_name NOT LIKE 'BIN$%' "
            "ORDER BY c.table_name, c.column_id",
            {"s": schema},
        )

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            "SELECT table_name, num_rows, last_analyzed FROM all_tables WHERE owner = :s",
            {"s": schema},
        )
        return {str(t): (int(n) if n is not None else -1, None) for t, n, _u in rows}

    def table_count(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> int:
        return int(
            conn.execute(
                sa.text(
                    "SELECT count(*) FROM all_objects WHERE owner IN :s "
                    "AND object_type IN ('TABLE', 'VIEW')"
                ).bindparams(sa.bindparam("s", expanding=True)),
                {"s": list(schemas) or [""]},
            ).scalar_one()
        )

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        privs = [str(r[0]) for r in conn.execute(sa.text("SELECT privilege FROM session_privs"))]
        # object grants on the schemas read: Oracle's own schemas grant PUBLIC writes on their
        # internal tables (XDB, MDSYS…), which no reader of the customer's data can avoid
        # and grants on some columns only, which all_tab_privs doesn't list
        objs = (
            [
                (f"{r[0]}.{r[1]}", str(r[2]))
                for view in ("all_tab_privs", "all_col_privs")
                for r in conn.execute(
                    sa.text(
                        f"SELECT DISTINCT table_schema, table_name, privilege FROM {view} "  # noqa: S608
                        "WHERE table_schema IN :schemas AND (grantee = USER "
                        "OR grantee = 'PUBLIC' OR grantee IN (SELECT role FROM session_roles))"
                    ).bindparams(sa.bindparam("schemas", expanding=True)),
                    {"schemas": list(schemas)},
                )
            ]
            if schemas
            else []
        )
        owned = int(conn.execute(sa.text("SELECT count(*) FROM user_tables")).scalar_one())
        return oracle_write_privileges(privs, objs, owned)

    def error(self, text: str, c: SqlCreds) -> str | None:
        if "ora-01017" in text:
            return "Wrong user or password."
        if "ora-12514" in text or "dpy-6001" in text:
            return f"Service {c.database} wasn't found on {c.host}."
        if "dpy-6005" in text or "dpy-4011" in text:
            return (
                f"Can't reach {c.host}:{c.port}. Check the host, port and that our IP is allowed."
            )
        return None


# =============================================================================================
# Snowflake (snowflake-sqlalchemy over the Snowflake connector)

SNOWFLAKE_READ = frozenset({"USAGE", "SELECT", "REFERENCES", "MONITOR", "READ"})
SNOWFLAKE_ADMIN = frozenset({"ACCOUNTADMIN", "SYSADMIN", "SECURITYADMIN", "USERADMIN", "ORGADMIN"})
_ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


_DB_ROLE = re.compile(r'(?:"(?:[^"]|"")+"|[A-Za-z_][\w$]*)\.(?:"(?:[^"]|"")+"|[A-Za-z_][\w$]*)')


def snowflake_write_privileges(
    role: str, grants: Callable[[str, str], Sequence[tuple[str, str, str]]]
) -> list[str]:
    """`grants(role, "ROLE" or "DATABASE ROLE")` → (privilege, granted_on, name) rows of SHOW
    GRANTS TO it. Walks the roles the role inherits, database roles too; any right beyond reading
    on anything but a warehouse is refused (a warehouse right runs or sizes compute; it can't
    change data)."""
    bad: list[str] = []
    if role.upper() in SNOWFLAKE_ADMIN:
        bad.append(f"ROLE {role.upper()}")
    seen: set[tuple[str, str]] = set()
    todo = [(role, "ROLE")]
    while todo:
        r, kind = todo.pop()
        if (r.upper(), kind) in seen:
            continue
        seen.add((r.upper(), kind))
        for priv, on, name in grants(r, kind):
            priv, on = priv.upper(), on.upper().replace("_", " ")
            if on in ("ROLE", "DATABASE ROLE") and priv == "USAGE":
                if on == "ROLE" and name.upper() in SNOWFLAKE_ADMIN:
                    bad.append(f"ROLE {name.upper()}")
                todo.append((name, on))
            elif on != "WAREHOUSE" and priv not in SNOWFLAKE_READ:
                bad.append(f"{priv} ON {on} {name}")
    return sorted(set(bad))


class Snowflake(Database):
    key = "snowflake"
    default_port = 443
    system_schemas = ("INFORMATION_SCHEMA",)
    types = {  # noqa: RUF012
        "number": "decimal",
        "decimal": "decimal",
        "numeric": "decimal",
        "int": "int",
        "integer": "int",
        "bigint": "int",
        "smallint": "int",
        "float": "float",
        "double": "float",
        "real": "float",
        "date": "date",
        "timestamp_ntz": "timestamp",
        "timestamp_ltz": "timestamp",
        "timestamp_tz": "timestamp",
        "datetime": "timestamp",
        "boolean": "bool",
        "text": "text",
        "varchar": "text",
        "char": "text",
        "string": "text",
    }

    def host(self, c: SqlCreds) -> str:
        return f"{c.opt('account')}.snowflakecomputing.com"

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        account = c.opt("account")
        if not _ACCOUNT.fullmatch(account):
            raise ValueError("account")
        query = {k: c.opt(k) for k in ("warehouse", "role") if c.opt(k)}
        url = sa.URL.create(
            "snowflake",
            username=c.user,
            password=c.password or None,
            host=account,
            database=c.database,
            query=query,
        )
        args: dict[str, Any] = {
            "login_timeout": 10,
            "network_timeout": timeout_s,
            "application": "othor_ai",
            "session_parameters": {
                "STATEMENT_TIMEOUT_IN_SECONDS": timeout_s,
                "QUERY_TAG": "othor_ai",
            },
        }
        if c.key:
            args["private_key"] = _der_key(c.key)
        eng = sa.create_engine(url, connect_args=args, poolclass=sa.pool.NullPool)

        @sa.event.listens_for(eng, "connect")
        def _session(dbapi_conn: Any, _rec: Any) -> None:
            cur = dbapi_conn.cursor()
            try:  # only the role named in the form: no secondary role adds a right
                cur.execute("USE SECONDARY ROLES NONE")
            finally:
                cur.close()

        return eng

    def guard(self, eng: sa.Engine, c: SqlCreds) -> None:
        """The account's name is checked (a private-link name resolves to a private address);
        the connector connects by name, as HTTPS needs."""

        @sa.event.listens_for(eng, "do_connect")
        def _guard(_d: Any, _rec: Any, _cargs: Any, _cparams: dict[str, Any]) -> None:
            hostguard.check(self.host(c), 443)

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            "SELECT table_name, row_count, last_altered FROM information_schema.tables "
            "WHERE table_schema = :s",
            {"s": schema},
        )
        return {str(t): (int(n) if n is not None else -1, _utc(u)) for t, n, u in rows}

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        role = str(conn.exec_driver_sql("SELECT CURRENT_ROLE()").scalar() or "")

        def grants(r: str, kind: str) -> list[tuple[str, str, str]]:
            # a database role's name comes back as DB.ROLE, each part quoted when it needs it
            name = self.quote(r)
            if kind == "DATABASE ROLE":
                name = r
                if not _DB_ROLE.fullmatch(r):
                    name = ".".join(self.quote(x.strip('"')) for x in r.split(".", 1))
            res = conn.exec_driver_sql(f"SHOW GRANTS TO {kind} {name}")
            keys = [str(k).lower() for k in list(res.keys())]
            out = []
            for row in res:
                d = dict(zip(keys, row, strict=False))
                out.append((str(d["privilege"]), str(d["granted_on"]), str(d["name"])))
            return out

        return snowflake_write_privileges(role, grants)

    def error(self, text: str, c: SqlCreds) -> str | None:
        if "incorrect username or password" in text or "jwt token is invalid" in text:
            return "Wrong user, password or key."
        if "does not exist or not authorized" in text and "database" in text:
            return f"Database {c.database} wasn't found, or the role can't use it."
        if "warehouse" in text and ("suspended" in text or "does not exist" in text):
            return "The warehouse wasn't found or can't be used by this role."
        if "account" in text and ("not found" in text or "could not be found" in text):
            return "That account wasn't found. Check the account name."
        if str(text) == "account":
            return "That account name isn't valid. Copy it from Snowflake's account menu."
        return None


def _der_key(pem: str) -> bytes:
    """A PEM private key (PKCS#8, unencrypted) as the DER bytes the connector takes."""
    from cryptography.hazmat.primitives import serialization

    k = serialization.load_pem_private_key(pem.encode(), password=None)
    return k.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


# =============================================================================================
# BigQuery (sqlalchemy-bigquery; a service account's JSON key)

BIGQUERY_SCOPE = "https://www.googleapis.com/auth/bigquery.readonly"
BIGQUERY_WRITE = (
    "bigquery.tables.updateData",
    "bigquery.tables.update",
    "bigquery.tables.delete",
    "bigquery.tables.setIamPolicy",
)
BIGQUERY_CHECKS_AT_ONCE = 8  # well under Google's 100 requests a second per user
BIGQUERY_CHECK_BATCH = 200  # a dataset or project grant shows in the first batch

GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 - an address
GOOGLE_UNIVERSE = "googleapis.com"
# the token addresses Google has written into its own keys; any of them is read as today's
GOOGLE_TOKEN_URIS = frozenset(
    {
        GOOGLE_TOKEN_URI,
        "https://accounts.google.com/o/oauth2/token",
        "https://www.googleapis.com/oauth2/v3/token",
        "https://www.googleapis.com/oauth2/v4/token",
    }
)
NOT_GOOGLE = "That key signs in somewhere other than Google. Download a new JSON key."


class NotGoogle(ValueError):
    """The key names a sign-in or API address that isn't Google's (NOT_GOOGLE)."""


def service_account(key: str) -> dict[str, Any]:
    """The fields of a service account's JSON key that a connection needs, and no other.
    ValueError when it isn't one; NotGoogle when it names an address that isn't Google's.

    The key is the customer's text, and google-auth posts to whatever `token_uri` says and calls
    the API at `universe_domain`, so both are always Google's own here. Every connection reads
    the key through this, so one stored earlier is held to it too."""
    try:
        info = json.loads(key)
    except ValueError as e:
        raise ValueError("key") from e
    if not isinstance(info, dict) or info.get("type") != "service_account":
        raise ValueError("key")
    for k in ("client_email", "private_key", "project_id"):
        if not info.get(k):
            raise ValueError("key")
    if str(info.get("token_uri") or GOOGLE_TOKEN_URI) not in GOOGLE_TOKEN_URIS:
        raise NotGoogle("key address")
    if str(info.get("universe_domain") or GOOGLE_UNIVERSE) != GOOGLE_UNIVERSE:
        raise NotGoogle("key address")
    return {
        "type": "service_account",
        "project_id": str(info["project_id"]),
        "client_email": str(info["client_email"]),
        "private_key": str(info["private_key"]),
        "private_key_id": str(info.get("private_key_id") or ""),
        "token_uri": GOOGLE_TOKEN_URI,
        "universe_domain": GOOGLE_UNIVERSE,
    }


class BigQuery(Database):
    key = "bigquery"
    default_port = 443
    quote_open, quote_close = "`", "`"
    types = {  # noqa: RUF012
        "int64": "int",
        "integer": "int",
        "numeric": "decimal",
        "bignumeric": "decimal",
        "float64": "float",
        "float": "float",
        "date": "date",
        "datetime": "timestamp",
        "timestamp": "timestamp",
        "bool": "bool",
        "boolean": "bool",
        "string": "text",
    }

    def host(self, c: SqlCreds) -> str:
        return "bigquery.googleapis.com"

    def quote(self, name: str) -> str:
        return "`" + name.replace("`", "\\`") + "`"

    def client(self, c: SqlCreds, timeout_s: int) -> Any:
        from google.cloud import bigquery
        from google.oauth2 import service_account as sa_creds

        info = service_account(c.key)
        make = sa_creds.Credentials.from_service_account_info
        creds = make(info, scopes=[BIGQUERY_SCOPE])  # type: ignore[no-untyped-call]
        cfg = bigquery.QueryJobConfig(job_timeout_ms=timeout_s * 1000, labels={"app": "othor_ai"})
        return bigquery.Client(
            project=c.database or info["project_id"],
            credentials=creds,
            location=c.opt("location") or None,
            default_query_job_config=cfg,
        )

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        project = c.database
        url = sa.URL.create("bigquery", host=project, query={"user_supplied_client": "True"})
        client = self.client(c, timeout_s)
        return sa.create_engine(url, connect_args={"client": client}, poolclass=sa.pool.NullPool)

    def guard(self, eng: sa.Engine, c: SqlCreds) -> None:
        """No host is entered, and `service_account` keeps the key's own addresses to Google's:
        nothing is left to check."""

    def visible_schemas(self, conn: sa.Connection, c: SqlCreds) -> tuple[str, ...]:
        region = re.sub(r"[^a-z0-9-]", "", (c.opt("location") or "us").lower())
        rows = conn.exec_driver_sql(
            f"SELECT schema_name FROM `region-{region}`.INFORMATION_SCHEMA.SCHEMATA "  # noqa: S608
            "ORDER BY schema_name"
        ).all()
        return tuple(str(r[0]) for r in rows)

    def columns(self, log: QueryLog, conn: sa.Connection, schema: str) -> list[Any]:
        ds = self.quote(schema)
        return log.run(
            conn,
            "SELECT c.table_name, c.column_name, c.data_type "  # noqa: S608
            f"FROM {ds}.INFORMATION_SCHEMA.COLUMNS c "
            f"JOIN {ds}.INFORMATION_SCHEMA.TABLES t ON t.table_name = c.table_name "
            "WHERE t.table_type IN ('BASE TABLE', 'VIEW') "
            "ORDER BY c.table_name, c.ordinal_position",
        )

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            f"SELECT table_id, row_count, last_modified_time FROM {self.quote(schema)}.__TABLES__",  # noqa: S608
        )
        out: dict[str, Estimate] = {}
        for t, n, ms in rows:
            u = dt.datetime.fromtimestamp(int(ms) / 1000, dt.UTC) if ms is not None else None
            out[str(t)] = (int(n) if n is not None else -1, u)
        return out

    def table_count(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> int:
        n = 0
        for s in schemas:
            n += int(
                conn.exec_driver_sql(
                    f"SELECT count(*) FROM {self.quote(s)}.INFORMATION_SCHEMA.TABLES "  # noqa: S608
                    "WHERE table_type IN ('BASE TABLE', 'VIEW')"
                ).scalar_one()
            )
        return n

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        client = conn.connection.dbapi_connection._client  # type: ignore[union-attr]
        return bigquery_write_rights(client, c.database, schemas)

    def error(self, text: str, c: SqlCreds) -> str | None:
        if text == "key address":
            return NOT_GOOGLE
        if str(text) == "key" or "invalid_grant" in text or "private key" in text:
            return "That key isn't a working service-account key. Download a new JSON key."
        if "not found: project" in text or ("project" in text and "not found" in text):
            return f"Project {c.database} wasn't found, or the key can't use it."
        if "bigquery api has not been used" in text or "service_disabled" in text:
            return "The BigQuery API is off in that project. Turn it on and try again."
        if "access denied" in text or "permission" in text:
            return "The service account can't read here. Give it BigQuery Data Viewer and Job User."
        return None


def bigquery_write_rights(client: Any, project: str, datasets: Sequence[str]) -> list[str]:
    """Every table's effective rights (its own, its dataset's, the project's) from
    tables.testIamPermissions; any right to change data, the table or its access is refused.

    One call per table, a few at a time. A dataset or project grant shows on every table, so the
    first batch finds it; a grant on one table is found wherever that table is."""
    from google.api_core.exceptions import NotFound

    def rights(table: str) -> list[str]:
        try:
            got = client.test_iam_permissions(f"{project}.{table}", list(BIGQUERY_WRITE))
        except NotFound:  # dropped since the list was made: nothing to read or change
            return []
        return [f"{p} ON {table}" for p in got.get("permissions") or []]

    tables = [
        f"{ds}.{name}"
        for ds in datasets
        for name in sorted(t.table_id for t in client.list_tables(f"{project}.{ds}"))
    ]
    with ThreadPoolExecutor(max_workers=BIGQUERY_CHECKS_AT_ONCE) as pool:
        for i in range(0, len(tables), BIGQUERY_CHECK_BATCH):
            batch = tables[i : i + BIGQUERY_CHECK_BATCH]
            bad = {b for found in pool.map(rights, batch) for b in found}
            if bad:
                return sorted(bad)
    return []


# =============================================================================================
# Redshift (the PostgreSQL wire protocol, through psycopg)

REDSHIFT_SYSTEM = (
    "pg_catalog",
    "information_schema",
    "pg_internal",
    "pg_automv",
    "catalog_history",
)
# what SHOW GRANTS may list without the login being able to change data. EXECUTE runs a function
# or procedure and TEMP makes a table only the session sees: neither is asked of PostgreSQL either
REDSHIFT_READ = frozenset(
    {"SELECT", "USAGE", "EXECUTE", "TEMP", "TEMPORARY", "REFERENCES", "RULE", "TRIGGER"}
)

# a role's system permissions that only show or explain
REDSHIFT_ROLE_READ = frozenset(
    {
        "ACCESS CATALOG",
        "ACCESS SYSTEM TABLE",
        "EXPLAIN RLS",
        "EXPLAIN MASKING",
        "IGNORE RLS",
        "ANALYZE",
        "CANCEL",
    }
)


def redshift_write_grants(
    rows: Sequence[dict[str, Any]], database: str, schemas: Sequence[str]
) -> list[str]:
    """The grants in SHOW GRANTS rows that can change what we'd read: on this database, on a
    schema read, or on anything in one. Empty = none."""
    bad = set()
    for row in rows:
        priv = str(row.get("privilege_type") or "").strip().upper()
        db = row.get("database_name")
        schema = str(row.get("schema_name") or "")
        if not priv or priv in REDSHIFT_READ or (db and str(db).lower() != database.lower()):
            continue
        if schema and schema not in schemas:
            continue
        name = str(row.get("object_name") or "")
        on = f"{schema}.{name}" if schema and name and name != schema else schema or "DATABASE"
        bad.add(f"{priv} ON {on}")
    return sorted(bad)


RIGHTS_UNREAD = "RIGHTS NOT LISTED"  # the only entry when a login's rights couldn't be read


class Redshift(Database):
    key = "redshift"
    default_port = 5439
    system_schemas = REDSHIFT_SYSTEM

    def __init__(self) -> None:
        from othor.connectors.sql import scan

        self.types = scan._PG_KIND  # Redshift reports PostgreSQL's type names

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        url = sa.URL.create(
            "postgresql+psycopg",
            username=c.user,
            password=c.password,
            host=c.host,
            port=c.port,
            database=c.database,
        )
        args = {
            "sslmode": {"require": "require", "verify-ca": "verify-ca", "disable": "disable"}[
                c.ssl
            ],
            "connect_timeout": 10,
            "application_name": "othor_ai",
        }
        eng = sa.create_engine(
            url, connect_args=args, poolclass=sa.pool.NullPool, use_native_hstore=False
        )

        @sa.event.listens_for(eng, "connect")
        def _session(dbapi_conn: Any, _rec: Any) -> None:
            with dbapi_conn.cursor() as cur:
                cur.execute(f"SET statement_timeout TO {int(timeout_s) * 1000}")
            dbapi_conn.commit()
            # psycopg then opens every transaction with BEGIN READ ONLY, which Redshift documents
            # (default_transaction_read_only, used for PostgreSQL, it doesn't)
            dbapi_conn.read_only = True

        return eng

    def pin(self, cparams: dict[str, Any], c: SqlCreds, addr: str) -> None:
        cparams["hostaddr"] = addr

    def visible_schemas(self, conn: sa.Connection, c: SqlCreds) -> tuple[str, ...]:
        rows = conn.execute(
            sa.text(
                "SELECT nspname FROM pg_namespace "
                "WHERE has_schema_privilege(nspname, 'USAGE') AND nspname NOT IN :sys "
                "AND nspname NOT LIKE 'pg\\_temp\\_%' ORDER BY nspname"
            ).bindparams(sa.bindparam("sys", expanding=True)),
            {"sys": list(REDSHIFT_SYSTEM)},
        ).all()
        return tuple(str(r[0]) for r in rows)

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            "SELECT c.relname, c.reltuples::bigint FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = :s AND c.relkind = 'r'",
            {"s": schema},
        )
        return {str(t): (int(n), None) for t, n in rows}

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        bad: list[str] = []
        user = conn.exec_driver_sql(
            "SELECT usesuper, usecreatedb FROM pg_user WHERE usename = current_user"
        ).one()
        for flag, label in zip(user, ("SUPERUSER", "CREATEDB"), strict=True):
            if flag:
                bad.append(label)
        if conn.exec_driver_sql(
            "SELECT has_database_privilege(current_database(), 'CREATE')"
        ).scalar_one():
            bad.append("CREATE ON DATABASE")
        for s in schemas:
            for p in ("CREATE", "ALTER", "DROP"):
                if conn.execute(
                    sa.text(f"SELECT has_schema_privilege(:s, '{p}')"),
                    {"s": s},
                ).scalar_one():
                    bad.append(f"{p} ON SCHEMA {s}")
        if schemas:
            # a materialized view is a view here, over a table of its own in the same schema. An
            # owner may drop, alter and truncate whatever its grants say
            name = "quote_ident(n.nspname) || '.' || quote_ident(c.relname)"
            asks = " OR ".join(
                f"has_table_privilege({name}, '{p}')"
                for p in ("INSERT", "UPDATE", "DELETE", "DROP")
            )
            writable = conn.execute(
                sa.text(
                    "SELECT n.nspname || '.' || c.relname FROM pg_class c "  # noqa: S608
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname IN :schemas AND c.relkind IN ('r', 'v', 'm') AND ("
                    "c.relowner = (SELECT usesysid FROM pg_user WHERE usename = current_user) "
                    f"OR {asks}) ORDER BY 1 LIMIT 5"
                ).bindparams(sa.bindparam("schemas", expanding=True)),
                {"schemas": list(schemas)},
            ).scalars()
            bad += [f"WRITE ON {t}" for t in writable]
        return bad or self._granted(conn, c, schemas)

    def _granted(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        """ALTER and TRUNCATE (and the rights above, granted for a whole database or schema) from
        SHOW GRANTS for the user and each role it holds, and what those roles may do anywhere.

        Asked last. An answer that can't be had refuses the login (RIGHTS_UNREAD), as every
        connector refuses rather than guesses."""
        unread = False

        def rows(sql: str) -> list[dict[str, Any]]:
            nonlocal unread
            try:
                res = conn.exec_driver_sql(sql)
                keys = [str(k).lower() for k in res.keys()]  # noqa: SIM118 - a result, not a dict
                return [dict(zip(keys, r, strict=False)) for r in res]
            except sa.exc.DBAPIError as e:
                log.warning("Redshift grants not listed: %s", type(e.orig).__name__)
                conn.rollback()  # the failed statement ended the transaction
                unread = True
                return []

        user = str(conn.exec_driver_sql("SELECT current_user").scalar_one())
        found = rows(f"SHOW GRANTS FOR {self.quote(user)}")
        held = {
            str(r["role_name"])
            for r in rows("SELECT user_name, role_name FROM svv_user_grants")
            if r["user_name"] == user
        }
        inside = rows("SELECT role_name, granted_role_name FROM svv_role_grants") if held else []
        while (
            more := {str(r["granted_role_name"]) for r in inside if r["role_name"] in held} - held
        ):
            held |= more
        for role in sorted(held):
            found += rows(f"SHOW GRANTS FOR ROLE {self.quote(role)}")
        bad = redshift_write_grants(found, c.database, schemas)
        # what the login may do anywhere: through a role it holds, or by its own right
        everywhere = rows(
            "SELECT system_privilege, identity_name, identity_type FROM svv_system_privileges"
        )
        bad += sorted(
            f"{r['system_privilege']} ({str(r['identity_type']).upper()} {r['identity_name']})"
            for r in everywhere
            if r["system_privilege"] not in REDSHIFT_ROLE_READ
            and (
                (r["identity_type"] == "role" and r["identity_name"] in held)
                or (r["identity_type"] == "user" and r["identity_name"] == user)
            )
        )
        return bad or ([RIGHTS_UNREAD] if unread else [])


# =============================================================================================
# ClickHouse (clickhouse-connect over HTTP or HTTPS)

CLICKHOUSE_READ = frozenset(
    {
        "SELECT",
        "SHOW",
        "SHOW DATABASES",
        "SHOW TABLES",
        "SHOW COLUMNS",
        "SHOW DICTIONARIES",
        "USAGE",
        "NONE",
    }
)
# One identifier in a grant's ON part: `quoted` (`` is a backtick inside), "quoted" ("" is a
# quote inside), *, or a bare name without quotes, dots, spaces or parens.
_CH_PART = r'(?:`(?:[^`]|``)*`|"(?:[^"]|"")*"|\*|[^\s`".()]+)'
_CH_GRANT = re.compile(
    rf"^GRANT\s+(?P<privs>.+?)\s+ON\s+(?P<db>{_CH_PART})(?:\.(?P<obj>{_CH_PART}))?\s+TO\s",
    re.I,
)
_CH_ROLE = re.compile(r"^GRANT\s+(?P<roles>[^()]+?)\s+TO\s", re.I)


def _ch_ident(part: str) -> str:
    if len(part) >= 2 and part[0] == part[-1] and part[0] in ("`", '"'):
        q = part[0]
        return part[1:-1].replace(q + q, q)
    return part


def clickhouse_write_privileges(grants: Sequence[str], database: str) -> list[str]:
    """The rights in `SHOW GRANTS` output beyond reading `database`. Empty = read-only.

    A GRANT line that can't be read counts as a write (refuse rather than guess); a line that is
    read and names another database doesn't count."""
    bad: list[str] = []
    for line in grants:
        line = line.strip()
        if not line.upper().startswith("GRANT"):
            continue
        if "\n" in line or "\r" in line or ";" in line.rstrip(";"):
            bad.append("UNREADABLE GRANT")
            continue
        m = _CH_GRANT.match(line)
        if not m:
            r = _CH_ROLE.match(line)
            if r and not re.search(r"(?:^|\s)ON\s", r.group("roles"), re.I):
                # a role's rights aren't listed here: refuse rather than guess
                bad += [f"ROLE {_ch_ident(x.strip())}" for x in r.group("roles").split(",")]
            else:
                bad.append("UNREADABLE GRANT")
            continue
        privs = re.sub(r"\([^)]*\)", "", m.group("privs"))  # column lists: SELECT(a, b)
        tokens = [p.strip().upper() for p in privs.split(",") if p.strip()]
        if "(" in privs or ")" in privs or re.search(r"\bON\b", privs, re.I) or not tokens:
            bad.append("UNREADABLE GRANT")
            continue
        if _ch_ident(m.group("db")) not in ("*", database):
            continue
        for p in tokens:
            if p not in CLICKHOUSE_READ:
                bad.append(p)
        if re.search(r"WITH\s+GRANT\s+OPTION", line, re.I):
            bad.append("GRANT OPTION")
    return sorted(set(bad))


def _no_redirects(c: SqlCreds) -> Any:
    """The connector's HTTP pool, never following a redirect: the server's answer could otherwise
    send the request on to an address nobody checked. ClickHouse itself never redirects."""
    from clickhouse_connect.driver.httputil import get_pool_manager_options
    from urllib3 import PoolManager

    class NoRedirects(PoolManager):
        def urlopen(self, method: str, url: str, *a: Any, **kw: Any) -> Any:
            return super().urlopen(method, url, **{**kw, "redirect": False})

    verify = c.ssl == "verify-ca"
    tls: dict[str, Any] = {"server_hostname": c.host}
    if verify:
        tls["assert_hostname"] = c.host
    return NoRedirects(**get_pool_manager_options(verify=verify, **tls))


class ClickHouse(Database):
    key = "clickhouse"
    default_port = 8443
    one_database = True

    def engine(self, c: SqlCreds, timeout_s: int) -> sa.Engine:
        from clickhouse_connect import json_impl

        # Python's own JSON, not orjson, which has open flaws and no fixed release (0.61.19)
        json_impl.set_json_library("python")
        url = sa.URL.create(
            "clickhousedb",
            username=c.user,
            password=c.password,
            host=c.host,
            port=c.port,
            database=c.database,
        )
        return sa.create_engine(
            url, connect_args=self.connect_args(c, timeout_s), poolclass=sa.pool.NullPool
        )

    def connect_args(self, c: SqlCreds, timeout_s: int) -> dict[str, Any]:
        return {
            "secure": c.ssl != "disable",
            "verify": c.ssl == "verify-ca",
            "connect_timeout": 10,
            "send_receive_timeout": timeout_s + 10,
            # reads only, whatever the user may do; LEFT JOIN misses are NULL, as elsewhere
            "readonly": "2",
            "join_use_nulls": "1",
            "max_execution_time": str(timeout_s),
        }

    def pin(self, cparams: dict[str, Any], c: SqlCreds, addr: str) -> None:
        cparams["server_host_name"] = c.host  # TLS still checks the name
        cparams["host"] = addr
        cparams["pool_mgr"] = _no_redirects(c)

    def kind(self, data_type: str) -> str:
        t = _strip(data_type)
        if re.fullmatch(r"u?int\d+", t):
            return "int"
        if t.startswith("float"):
            return "float"
        if t.startswith("decimal"):
            return "decimal"
        if t in ("date", "date32"):
            return "date"
        if t.startswith("datetime"):
            return "timestamp"
        if t in ("bool", "boolean"):
            return "bool"
        if t in ("string", "fixedstring", "uuid") or t.startswith("enum"):
            return "text"
        return "other"

    def columns(self, log: QueryLog, conn: sa.Connection, schema: str) -> list[Any]:
        return log.run(
            conn,
            "SELECT table, name, type FROM system.columns WHERE database = :s "
            "ORDER BY table, position",
            {"s": schema},
        )

    def estimates(self, log: QueryLog, conn: sa.Connection, schema: str) -> dict[str, Estimate]:
        rows = log.run(
            conn,
            "SELECT name, total_rows, metadata_modification_time FROM system.tables "
            "WHERE database = :s",
            {"s": schema},
        )
        return {str(t): (int(n) if n is not None else -1, _utc(u)) for t, n, u in rows}

    def table_count(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> int:
        return int(
            conn.execute(
                sa.text("SELECT count() FROM system.tables WHERE database = :s"),
                {"s": c.database},
            ).scalar_one()
        )

    def write_rights(self, conn: sa.Connection, c: SqlCreds, schemas: Sequence[str]) -> list[str]:
        bad = []
        ro = conn.exec_driver_sql("SELECT getSetting('readonly')").scalar()
        if str(ro) not in ("1", "2"):
            bad.append("READONLY OFF")  # the session couldn't be made read-only: refuse
        grants = [str(r[0]) for r in conn.exec_driver_sql("SHOW GRANTS")]
        return bad + clickhouse_write_privileges(grants, c.database)

    def error(self, text: str, c: SqlCreds) -> str | None:
        if "authentication failed" in text or "code: 516" in text:
            return "Wrong user or password."
        if "is readonly" in text:  # a readonly = 1 user can't set the session's settings
            return (
                "This user's settings are locked (readonly = 1). Run ALTER USER "
                f"{c.user} SETTINGS readonly = 2, then try again."
            )
        if "code: 81" in text or ("database" in text and "doesn't exist" in text):
            return f"Database {c.database} wasn't found on {c.host}."
        return None


_ALL: dict[str, Database] = {}


def get(key: str) -> Database | None:
    """The database for a SqlCreds dialect; None for PostgreSQL and MySQL (scan.py's own)."""
    if not _ALL:
        for cls in (SqlServer, Oracle, Snowflake, BigQuery, Redshift, ClickHouse):
            db = cls()
            _ALL[db.key] = db
    return _ALL.get(key)


DEFAULT_PORT = {
    "mssql": SqlServer.default_port,
    "oracle": Oracle.default_port,
    "snowflake": Snowflake.default_port,
    "bigquery": BigQuery.default_port,
    "redshift": Redshift.default_port,
    "clickhouse": ClickHouse.default_port,
}
