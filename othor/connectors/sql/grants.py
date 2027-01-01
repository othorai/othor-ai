# SPDX-License-Identifier: Apache-2.0
"""Read-only verification at Test connection (docs/05, non-negotiable 3).

Any right to change data or structure refuses the user. TEMP on Postgres is allowed: PUBLIC holds
it by default and we never create temp tables.

0.61.17: on PostgreSQL, also what a login could change some other way than a right of its own on a
table: a role it can switch to, a sequence, the server's files and programs, and a function that
writes with its owner's rights. What the function check can't see is in docs/security.md.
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


_FOUND = {
    "ROLE": "It can switch to the role {}, which can change data.",
    "SEQUENCE": "It can change the sequence {}.",
    "FUNCTION": "It can run {}, which changes data.",
    "SERVER": "It can use files or programs on the database server ({}).",
}


def refusal(bad: Sequence[str]) -> str:
    """What the owner reads: REFUSED, and what was found where a look at the login's own table
    rights wouldn't show it (at most two, so the line stays short)."""
    found = []
    for b in bad:
        kind, _, name = b.partition(" ")
        if kind in _FOUND and name:
            found.append(_FOUND[kind].format(name))
    return " ".join([REFUSED, *found[:2]])


# --- what a PostgreSQL login could change some other way than a table right of its own (0.61.17)

_SERVER_ROLES = ("pg_write_server_files", "pg_execute_server_program")
_TABLE_WRITES = "'INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER, REFERENCES'"
_ROLES = f"""
SELECT r.rolname FROM pg_roles r
WHERE r.rolname <> current_user AND pg_has_role(current_user, r.oid, 'MEMBER') AND (
  r.rolsuper OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication OR r.rolbypassrls
  OR has_database_privilege(r.oid, current_database(), 'CREATE')
  OR EXISTS (SELECT 1 FROM pg_namespace n
    WHERE n.nspname = ANY(:schemas) AND has_schema_privilege(r.oid, n.oid, 'CREATE'))
  OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY(:schemas) AND CASE
      WHEN c.relkind IN ('r','p','v','m','f') THEN
        has_table_privilege(r.oid, c.oid, {_TABLE_WRITES})
        OR has_any_column_privilege(r.oid, c.oid, 'INSERT, UPDATE, REFERENCES')
      WHEN c.relkind = 'S' THEN has_sequence_privilege(r.oid, c.oid, 'USAGE, UPDATE')
      ELSE false END))
ORDER BY 1 LIMIT 5"""  # noqa: S608 (constants only)
_SEQUENCES = """
SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = ANY(:schemas)
  AND CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(c.oid, 'USAGE, UPDATE') ELSE false END
ORDER BY 1 LIMIT 5"""
# a function that runs with its owner's rights, that this login may run, and that isn't an
# extension's own or a trigger's. One that runs with the caller's rights can't write for a login
# that can't
_FUNCTIONS = """
SELECT n.nspname || '.' || p.proname, l.lanname,
  CASE WHEN p.prosrc = '' THEN pg_get_functiondef(p.oid) ELSE p.prosrc END
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
WHERE p.prosecdef AND p.provolatile = 'v'
  AND p.prorettype NOT IN ('trigger'::regtype, 'event_trigger'::regtype)
  AND p.proowner <> (SELECT oid FROM pg_roles WHERE rolname = current_user)
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND has_schema_privilege(n.oid, 'USAGE') AND has_function_privilege(p.oid, 'EXECUTE')
  AND NOT EXISTS (SELECT 1 FROM pg_depend d
    WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e')
ORDER BY 1"""
_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_TEXT = re.compile(r"'(?:[^']|'')*'")
_NOT_A_WRITE = re.compile(r"\bfor\s+(?:no\s+key\s+)?update\b|\bcreate\s+(?:local\s+)?temp", re.I)
_WRITES = re.compile(
    r"\b(?:insert|update|delete|truncate|merge|alter|drop|create|grant|revoke|copy|call|execute|"
    r"nextval|setval)\b",
    re.I,
)


def function_writes(language: str, body: str) -> bool:
    """Whether a function's own text changes something. Statements it builds as text (EXECUTE)
    and languages with no text to read count as writing; what the functions it calls do isn't
    followed."""
    if language in ("c", "internal"):
        return True
    if language in ("sql", "plpgsql"):
        body = _TEXT.sub("''", _COMMENT.sub(" ", body))
    return _WRITES.search(_NOT_A_WRITE.sub(" ", body)) is not None


def _postgres_other_ways(conn: sa.Connection, schemas: Sequence[str]) -> list[str]:
    names = {"schemas": list(schemas)}
    bad = [
        f"SERVER {r}"
        for r in conn.execute(
            sa.text(
                "SELECT rolname FROM pg_roles WHERE rolname = ANY(:server) "
                "AND pg_has_role(current_user, oid, 'MEMBER') ORDER BY 1"
            ),
            {"server": list(_SERVER_ROLES)},
        ).scalars()
    ]
    bad += [f"ROLE {r}" for r in conn.execute(sa.text(_ROLES), names).scalars()]
    bad += [f"SEQUENCE {r}" for r in conn.execute(sa.text(_SEQUENCES), names).scalars()]
    writers = [
        str(name)
        for name, language, body in conn.execute(sa.text(_FUNCTIONS.replace("::", "\\:\\:")))
        if function_writes(str(language), str(body or ""))
    ]
    return bad + [f"FUNCTION {f}" for f in dict.fromkeys(writers)][:5]


def postgres_check(conn: sa.Connection, schemas: Sequence[str]) -> list[str]:
    """Role attributes, database and schema CREATE, any write right on a table we'd read,
    whole-table or on some columns only, and the other ways to change something (0.61.17)."""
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
    if "SUPERUSER" not in bad:  # a superuser is in every role: refused already
        bad += _postgres_other_ways(conn, schemas)
    return bad
