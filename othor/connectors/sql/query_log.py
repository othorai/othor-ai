# SPDX-License-Identifier: Apache-2.0
"""Every SQL statement sent to a customer source goes through here (docs/03 `run_query`).

`guard_sql` refuses a statement that names a personal column of a table it touches (non-negotiable
3: personal columns are never read). `QueryLog` keeps what ran, for the `run_query` table.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa

_STRING = re.compile(r"'(?:[^']|'')*'")
_IDENT = re.compile(r'"((?:[^"]|"")+)"|`((?:[^`]|``)+)`|\b([A-Za-z_][A-Za-z0-9_$]*)\b')
# every column at once (a star after SELECT, a comma or a table's dot), never count(*) or a product
_STAR = re.compile(r"(?:\bSELECT|\bDISTINCT|\bALL|,|\.)\s*\*", re.IGNORECASE)


class PersonalColumnInQuery(RuntimeError):
    """A query named a personal column. It was not sent."""


def identifiers(sql: str) -> set[str]:
    body = _STRING.sub("''", sql)
    out = set()
    for m in _IDENT.finditer(body):
        quoted = (m.group(1) or "").replace('""', '"') or (m.group(2) or "").replace("``", "`")
        out.add((quoted or m.group(3)).lower())
    return out


def reads_every_column(sql: str) -> bool:
    return _STAR.search(_IDENT.sub(lambda m: m.group(3) or "x", _STRING.sub("''", sql))) is not None


# a table's name, or (schema, name): two schemas may each have a "customers"
Personal = Mapping[str | tuple[str, str], set[str]]


def personal_map(tables: Iterable[Any], source_id: Any = None) -> dict[Any, set[str]]:
    """The catalog tables' personal columns for `guard_sql`, one source's when it is named. The
    same schema and name in two sources: both lists together, never the last one only."""
    out: dict[Any, set[str]] = {}
    for t in tables:
        if t.personal and (source_id is None or str(t.source_id) == str(source_id)):
            key = (t.schema.lower(), t.name.lower()) if t.schema else t.name.lower()
            for k in (key, *([t.duck_table.lower()] if t.duck_table else [])):
                out[k] = out.get(k, set()) | {c.lower() for c in t.personal}
    return out


def guard_sql(sql: str, personal: Personal) -> None:
    """`personal` maps a table (its name, or its schema and name) to its personal column names
    (lower case). A statement that names no schema we know for that table is checked against every
    table of the name."""
    ids = identifiers(sql)
    star = reads_every_column(sql)
    named = {k[1] for k in personal if isinstance(k, tuple) and k[0] in ids and k[1] in ids}
    for key, cols in personal.items():
        schema, table = key if isinstance(key, tuple) else ("", key.lower())
        if table in ids and (not schema or schema in ids or table not in named):
            hit = ids & {c.lower() for c in cols}
            if hit or (star and cols):  # a star names none and reads them all (0.61.17)
                # name the table only: column names of personal data stay out of logs too
                raise PersonalColumnInQuery(f"query names a personal column of {table}")


@dataclass(frozen=True)
class LoggedQuery:
    sql: str
    params: dict[str, Any]
    rows: int
    duration_ms: int
    hash: str


@dataclass
class QueryLog:
    personal: Personal = field(default_factory=dict)
    entries: list[LoggedQuery] = field(default_factory=list)

    def record(self, sql: str, params: dict[str, Any], *, rows: int, ms: int) -> None:
        h = hashlib.sha256(sql.encode()).hexdigest()
        self.entries.append(LoggedQuery(sql, dict(params), rows, ms, h))

    def run(self, conn: sa.Connection, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        """Guard, execute, log. Returns all rows (aggregates only; never table rows)."""
        guard_sql(sql, self.personal)
        t0 = time.perf_counter()
        res = conn.execute(sa.text(sql), params or {})
        rows = list(res.fetchall()) if res.returns_rows else []
        self.record(sql, params or {}, rows=len(rows), ms=int((time.perf_counter() - t0) * 1000))
        return rows
