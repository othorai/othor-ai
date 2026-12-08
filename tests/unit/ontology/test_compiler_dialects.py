# SPDX-License-Identifier: Apache-2.0
"""Connectors Set 1 (C1, 1 Dec 2026): the sample Business Model's numbers compile for every
database Othor AI reads in place, each in its own dialect: quoting, row limits, month and Monday
weeks, day arithmetic, :name parameters, and the back-fill calendar without recursion."""

from __future__ import annotations

import dataclasses
import os
import re

import pytest
import sqlglot
from sqlglot import exp

from othor.core.tenancy import tenant_scope
from othor.ontology import service
from othor.ontology.compiler import compile_records
from othor.ontology.compiler.api import company_settings
from othor.ontology.compiler.catalog import Catalog, load_catalog

KINDS = {  # kind -> sqlglot dialect
    "sqlserver": "tsql",
    "oracle": "oracle",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "redshift": "redshift",
    "clickhouse": "clickhouse",
}


def _as(cat: Catalog, kind: str) -> Catalog:
    """The sample catalog with every database table moved to `kind` (Sheets stay Sheets)."""
    out = Catalog()
    for key, t in cat.tables.items():
        out.tables[key] = (
            t if t.source_kind == "gsheets" else dataclasses.replace(t, source_kind=kind)
        )
    for name, (sid, k) in cat.sources.items():
        out.sources[name] = (sid, k if k == "gsheets" else kind)
    return out


@pytest.fixture
def compiled(world):
    with world.sf() as s, tenant_scope(world.cid):
        records = {(r.type, r.key): r.body for r in service.active(s)}
        cat = load_catalog(s)
        company = company_settings(world.company(s))
    return {k: compile_records(records, _as(cat, k), company, 1) for k in KINDS}


def _sqls(doc, dialect):
    for key, m in sorted(doc["metrics"].items()):
        if m.get("dialect") != dialect:
            continue
        for q, sql in sorted((m.get("queries") or {}).items()):
            yield key, q, sql
        if m.get("evidence"):
            yield key, "evidence", m["evidence"]


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_every_number_compiles_parses_and_reads_only(compiled, kind):
    d = KINDS[kind]
    doc = compiled[kind]
    n = 0
    dump = os.environ.get("OTHOR_DUMP_DIALECT_SQL")
    for key, q, sql in _sqls(doc, d):
        if dump:
            with open(f"{dump}/{kind}.sql", "a") as f:
                f.write(f"-- {key} {q}\n{sql};\n\n")
        tree = sqlglot.parse_one(sql.replace(":", "__p_"), read=d)
        assert isinstance(tree, exp.Select | exp.Union), (key, q)
        for bad in (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Command):
            assert tree.find(bad) is None, (key, q)
        # one parameter style for every engine: :name, never @name, %(name)s or {name: }
        assert not re.search(r"@\w|%\(\w+\)s|\{\w+:", sql), (key, q)
        n += 1
    assert n > 150


QUOTE = {  # the fact table's alias, quoted
    "sqlserver": "[t].",
    "oracle": '"t".',
    "snowflake": '"t".',
    "bigquery": "`t`.",
    "redshift": '"t".',
    "clickhouse": '"t".',
}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_identifiers_are_quoted_the_engines_way(compiled, kind):
    sqls = [sql for _k, _q, sql in _sqls(compiled[kind], KINDS[kind])]
    joined = "\n".join(sqls)
    assert QUOTE[kind] in joined
    if kind == "sqlserver":
        assert '"' not in re.sub(r"'[^']*'", "", joined)


@pytest.mark.parametrize(
    ("kind", "month", "week"),
    [
        ("sqlserver", "DATEFROMPARTS(", "DATEDIFF(DAY, '19000101'"),
        ("oracle", "TRUNC(", "'IW')"),
        ("snowflake", "DATE_TRUNC('MONTH'", "DAYOFWEEKISO("),
        ("bigquery", "DATE_TRUNC(", "ISOWEEK)"),
        ("redshift", "DATE_TRUNC('MONTH'", "DATE_TRUNC('WEEK'"),
        ("clickhouse", "toStartOfMonth(", "toMonday("),
    ],
)
def test_months_and_monday_weeks_use_each_engines_own_function(compiled, kind, month, week):
    joined = "\n".join(sql for _k, _q, sql in _sqls(compiled[kind], KINDS[kind]))
    assert month in joined
    assert week in joined


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_backfill_calendar_needs_no_recursion(compiled, kind):
    found = 0
    for _key, q, sql in _sqls(compiled[kind], KINDS[kind]):
        if q.startswith("backfill"):
            assert "RECURSIVE" not in sql.upper()
            # the calendar's name quoted where it's read (Oracle, Snowflake upper-case bare names)
            assert re.search(r'WITH ("cal"|\[cal\]|`cal`) AS', sql), sql[:40]
            assert '"tens"' in sql or "[tens]" in sql or "`tens`" in sql
            found += 1
    assert found


def test_row_limits_follow_each_engine(compiled):
    ev = {k: [m["evidence"] for m in compiled[k]["metrics"].values() if m.get("evidence")]
          for k in KINDS}  # fmt: skip
    assert all("TOP " in e for e in ev["sqlserver"])
    assert all("FETCH FIRST" in e for e in ev["oracle"])
    for k in ("snowflake", "bigquery", "redshift", "clickhouse"):
        assert all("LIMIT " in e for e in ev[k]), k


def test_oracle_adds_days_without_date_add(compiled):
    joined = "\n".join(sql for _k, _q, sql in _sqls(compiled["oracle"], "oracle"))
    assert "DATE_ADD" not in joined.upper()
    assert "DATEADD" not in joined.upper()
    assert "DUAL" in joined  # the calendar's numbers
