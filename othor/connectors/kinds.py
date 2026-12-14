# SPDX-License-Identifier: Apache-2.0
"""Data-source kinds (M20.1, v0.20): the facts each kind of source has, in one place, so a
plug-in can add a kind (owner, 16 Nov 2026: "a different type of datasource") without the core
naming it.

Two families:
- `sql`: read in place over a read-only role (PostgreSQL, MySQL; from C1, 1 Dec 2026: SQL
  Server, Oracle, Snowflake, BigQuery, Redshift, ClickHouse); the compiled SQL runs on the source
  in its own dialect (`dialect` is sqlglot's name for it).
- `local`: fetched each night into the instance's own DuckDB (Google Sheets), and the compiled
  SQL runs there. A plug-in kind (an API, an outside data feed) is a local kind: its `fetch`
  writes its tables the way Sheets does (`connectors.sheets.read.duckdb_table` naming).

The core's three kinds keep their own scan and read code; a plug-in kind brings `scan`, `test`
and `fetch`. Read-only, personal columns and determinism are checked on the shared path, not
per kind."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

Family = Literal["sql", "local"]


@dataclass(frozen=True)
class ConnectorKind:
    kind: str  # stored on source.kind
    label: str  # "PostgreSQL", "Google Sheets"
    short: str  # the source tile's letters: "PG"
    family: Family
    dialect: str  # the compiler's (sqlglot's) dialect: postgres · mysql · tsql · … · duckdb
    sqlalchemy: str | None = None  # `othor.connectors.sql.databases` key for a sql kind
    # a plug-in kind's own work; the core's kinds leave these empty
    scan: Callable[..., Any] | None = None  # (ctx, src, secret, payload)
    test: Callable[..., Any] | None = None  # (ctx, src, secret)
    fetch: Callable[..., Any] | None = None  # (settings, sf, key, source_id, clock) -> result


CORE: tuple[ConnectorKind, ...] = (
    ConnectorKind("postgres", "PostgreSQL", "PG", "sql", "postgres", "postgresql"),
    ConnectorKind("mysql", "MySQL", "MY", "sql", "mysql", "mysql"),
    # Connectors Set 1 (C1, owner 1 Dec 2026): more databases read in place, the same contract
    ConnectorKind("sqlserver", "SQL Server", "MS", "sql", "tsql", "mssql"),
    ConnectorKind("oracle", "Oracle", "OR", "sql", "oracle", "oracle"),
    ConnectorKind("snowflake", "Snowflake", "SF", "sql", "snowflake", "snowflake"),
    ConnectorKind("bigquery", "BigQuery", "BQ", "sql", "bigquery", "bigquery"),
    ConnectorKind("redshift", "Redshift", "RS", "sql", "redshift", "redshift"),
    ConnectorKind("clickhouse", "ClickHouse", "CH", "sql", "clickhouse", "clickhouse"),
    ConnectorKind("gsheets", "Google Sheets", "GS", "local", "duckdb"),
)


def all_kinds() -> tuple[ConnectorKind, ...]:
    """The core's kinds, then each plug-in's."""
    from othor.core import plugins

    return CORE + tuple(c for c in plugins.connectors() if isinstance(c, ConnectorKind))


def get(kind: str) -> ConnectorKind:
    for k in all_kinds():
        if k.kind == kind:
            return k
    raise KeyError(f"unknown source kind {kind!r}")


def is_local(kind: str) -> bool:
    return get(kind).family == "local"


def sql_kinds() -> tuple[ConnectorKind, ...]:
    """The database kinds read in place, in the order Add source lists them."""
    return tuple(k for k in all_kinds() if k.family == "sql" and k.scan is None)


def label(kind: str) -> str:
    """ "PostgreSQL", "SQL Server"; an unknown kind (a plug-in since removed): the kind itself."""
    try:
        return get(kind).label
    except KeyError:
        return kind


def short(kind: str) -> str:
    try:
        return get(kind).short
    except KeyError:
        return "?"


class ByKind(dict[str, str]):
    """kind -> one fact of it ("label", "short", "dialect"), read from the kinds when asked, so
    a plug-in's kind is in it too; `.get` of an unknown kind gives the default."""

    def __init__(self, fact: str) -> None:
        super().__init__()
        self._fact = fact

    def __missing__(self, kind: str) -> str:
        try:
            return str(getattr(get(kind), self._fact))
        except KeyError:
            # a plug-in's kind whose plug-in isn't loaded now (a lapsed licence): its sources
            # still list, by the kind's own name; the compiler's dialect has no stand-in
            if self._fact == "label":
                return kind
            if self._fact == "short":
                return "?"
            raise

    def get(self, kind: str, default: str | None = None) -> str | None:  # type: ignore[override]
        try:
            return self[kind]
        except KeyError:
            return default


# databases whose scan reads one database the form names, not schemas (no Schemas panel)
ONE_DATABASE = frozenset({"mysql", "clickhouse"})


def schema_kinds() -> frozenset[str]:
    """The database kinds with schemas to choose (PostgreSQL, SQL Server, Oracle, …)."""
    return frozenset(x.kind for x in sql_kinds() if x.kind not in ONE_DATABASE)


def dialect(kind: str) -> str | None:
    """The compiler's dialect for a kind, or None for an unknown kind."""
    try:
        return get(kind).dialect
    except KeyError:
        return None
