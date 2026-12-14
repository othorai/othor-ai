# SPDX-License-Identifier: Apache-2.0
"""Read-only verification at Test connection (docs/05, non-negotiable 3).

Any right to change data or structure refuses the user. TEMP on Postgres is allowed: PUBLIC holds
it by default and we never create temp tables.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

import sqlalchemy as sa

REFUSED = "This user can change data. Create a read-only user and try again."

# MySQL privileges that read only.
_MYSQL_READ = {"SELECT", "SHOW VIEW", "USAGE", "SHOW DATABASES", "PROCESS"}
# One name in a grant's ON part: `quoted` (`` is a backtick inside), bare, or *.
_PART = r"(?:`(?:[^`]|``)*`|\*|[^\s`.]+)"
_GRANT = re.compile(
    r"^GRANT\s+(?P<privs>.+?)\s+ON\s+(?:(?P<kind>FUNCTION|PROCEDURE|TABLE)\s+)?"
    rf"(?P<db>{_PART})(?:\.(?P<obj>{_PART}))?\s+TO\s",
    re.I,
)
_ROLE_GRANT = re.compile(r"^GRANT\s+`?(?P<role>[^`@\s]+)`?@\S+\s+TO\s", re.I)
_PROXY = re.compile(r"^GRANT\s+PROXY\s+ON\s", re.I)


def _name(part: str) -> str:
    if part.startswith("`") and part.endswith("`") and len(part) >= 2:
        return part[1:-1].replace("``", "`")
    return part


def _db_matches(pattern: str, database: str, *, wildcards: bool) -> bool:
    """MySQL's reading of a grant's database name (#242): on a database-level grant (`db`.*)
    `%` and `_` are wildcards and a backslash escapes them; on a table or routine the name is
    literal (escapes still removed). Case is ignored, so a doubtful match refuses."""
    if pattern == "*":
        return True
    out: list[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if wildcards and ch == "%":
            out.append(".*")
        elif wildcards and ch == "_":
            out.append(".")
        else:
            out.append(re.escape(ch))
        i += 1
    return re.fullmatch("".join(out), database, re.I | re.S) is not None


def mysql_write_privileges(grants: Sequence[str], database: str) -> list[str]:
    """The privileges in `SHOW GRANTS` output that can change `database`. Empty = read-only.

    A GRANT line that can't be read counts as a write (refuse rather than guess); a line that is
    read and names another database doesn't count."""
    bad: list[str] = []
    for line in grants:
        line = line.strip()
        if not line.upper().startswith("GRANT") or _PROXY.match(line):
            continue
        m = _GRANT.match(line)
        if not m:
            r = _ROLE_GRANT.match(line)
            # a granted role's rights aren't listed here: refuse rather than guess
            bad.append(f"ROLE {r.group('role')}" if r else "UNREADABLE GRANT")
            continue
        if (m.group("kind") or "").upper() in ("FUNCTION", "PROCEDURE"):
            continue
        obj = m.group("obj")
        db_level = obj is None or obj == "*"
        if not _db_matches(_name(m.group("db")), database, wildcards=db_level):
            continue
        privs = re.sub(r"\([^)]*\)", "", m.group("privs"))  # column lists: UPDATE (`a`, `b`)
        for p in privs.split(","):
            p = p.strip().upper()
            if p and p not in _MYSQL_READ:
                bad.append(p)
        if re.search(r"WITH\s+GRANT\s+OPTION", line, re.I):
            bad.append("GRANT OPTION")
    return sorted(set(bad))


def mysql_check(conn: sa.Connection, database: str) -> list[str]:
    rows = conn.exec_driver_sql("SHOW GRANTS FOR CURRENT_USER()").fetchall()
    return mysql_write_privileges([str(r[0]) for r in rows], database)


def postgres_check(conn: sa.Connection, schemas: Sequence[str]) -> list[str]:
    """Role attributes, database and schema CREATE, and any write right on a table we'd read,
    whole-table or on some columns only."""
    bad: list[str] = []
    role = conn.exec_driver_sql(
        "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = current_user"
    ).one()
    for flag, label in zip(
        role,
        ("SUPERUSER", "CREATEROLE", "CREATEDB", "REPLICATION", "BYPASSRLS"),
        strict=True,
    ):
        if flag:
            bad.append(label)
    if conn.exec_driver_sql(
        "SELECT has_database_privilege(current_database(), 'CREATE')"
    ).scalar_one():
        bad.append("CREATE ON DATABASE")
    for s in schemas:
        ok = conn.execute(
            sa.text("SELECT has_schema_privilege(:s, 'CREATE')"), {"s": s}
        ).scalar_one()
        if ok:
            bad.append(f"CREATE ON SCHEMA {s}")
    writable = (
        conn.execute(
            sa.text(
                "SELECT n.nspname || '.' || c.relname FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = ANY(:schemas) AND c.relkind IN ('r','p','v','m','f') "
                "AND has_table_privilege(c.oid, "
                "'INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER, REFERENCES') "
                "ORDER BY 1 LIMIT 5"
            ),
            {"schemas": list(schemas)},
        )
        .scalars()
        .all()
    )
    # #242: a right on some columns only (GRANT UPDATE (status) ON t) isn't a table right
    columns = (
        conn.execute(
            sa.text(
                "SELECT DISTINCT n.nspname || '.' || c.relname FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 "
                "AND NOT a.attisdropped "
                "WHERE n.nspname = ANY(:schemas) AND c.relkind IN ('r','p','v','m','f') "
                "AND has_column_privilege(c.oid, a.attnum, 'INSERT, UPDATE, REFERENCES') "
                "ORDER BY 1 LIMIT 5"
            ),
            {"schemas": list(schemas)},
        )
        .scalars()
        .all()
    )
    for t in [*writable, *columns]:
        if f"WRITE ON {t}" not in bad:
            bad.append(f"WRITE ON {t}")
    return bad
