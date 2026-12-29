# SPDX-License-Identifier: Apache-2.0
"""The `bins` probe (0.41, the pile-up chart, owner decision 4 of 26 Nov 2026): counts per band
around a threshold's limit, made from the compiled threshold query (aggregates only, no rows, the
same table, filters and dates), and the compiled threshold query itself unchanged (its spec
hash, so every run's seeds, stay as they were)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import duckdb
import pytest

from othor.ontology.compiler.build import _from, _table
from othor.ontology.compiler.catalog import Catalog, ColumnInfo, TableInfo
from othor.ontology.compiler.probes import _threshold, threshold_bins
from othor.ontology.compiler.render import Rules

# the compiled threshold query before 0.41, byte for byte (Postgres)
BEFORE_PG = (
    "SELECT\n  SUM(\n    CASE\n      WHEN \"t\".\"discount_amount\" >= '500000' - '50000' AND "
    '"t"."discount_amount" < \'500000\'\n      THEN 1\n      ELSE 0\n    END\n  ) AS "below",\n'
    '  SUM(\n    CASE\n      WHEN "t"."discount_amount" >= \'500000\' AND '
    "\"t\".\"discount_amount\" < '500000' + '50000'\n      THEN 1\n      ELSE 0\n    END\n  ) AS "
    '"above",\n  COUNT(*) AS "events"\nFROM "erp_db"."approvals" AS "t"\nWHERE\n  '
    '"t"."approved_at" >= CAST(:from AS DATE)\n  AND "t"."approved_at" < CAST(:to AS DATE)'
)


def _compiled(kind: str, *, limit: object = "500000", band: object = "50000") -> dict:
    c = Catalog()
    c.tables[("erp", "erp_db", "approvals")] = TableInfo(
        "id",
        "erp",
        kind,
        "erp_db",
        "approvals",
        "approvals",
        "fact",
        False,
        {
            "discount_amount": ColumnInfo("discount_amount", "decimal", False),
            "approved_at": ColumnInfo("approved_at", "date", False),
            "approver_email": ColumnInfo("approver_email", "text", True),  # personal
        },
        row_count=10,
        duck_table="approvals" if kind == "gsheets" else None,
    )
    body = {
        "table": {"source": "erp", "schema": "erp_db", "table": "approvals"},
        "column": "discount_amount",
        "limit": limit,
        "band": band,
        "date": "approved_at",
        "label": "discount approval limit",
    }
    return _threshold("approval_limit", body, c, Rules(), _from, _table)


# #386 (14 Dec 2026, owner OK 13 Dec): the limit and band are numbers, not quoted text, which
# PostgreSQL refuses ('25000' - '2500'); a spec compiled before keeps its bins (replay)
AFTER_PG = BEFORE_PG.replace("'500000'", "500000").replace("'50000'", "50000")


def test_the_compiled_threshold_query_writes_numbers():
    assert _compiled("postgres")["sql"] == AFTER_PG
    assert "'" not in AFTER_PG.partition("FROM")[0]


def test_a_spec_compiled_before_386_still_gives_its_bins():
    from othor.ontology.compiler.catalog import DIALECT

    t = _compiled("postgres")
    old = threshold_bins(BEFORE_PG, DIALECT["postgres"], t["limit"], t["band"])
    new = threshold_bins(t["sql"], DIALECT["postgres"], t["limit"], t["band"])
    assert old is not None and new is not None
    assert old[1:] == new[1:]  # the same bands
    assert old[0].partition("\nFROM ")[0] == new[0].partition("\nFROM ")[0]  # same counts


def test_string_limits_run_on_duckdb_now():
    t = _compiled("gsheets")  # "500000" and "50000" as text, as the Business Model stores them
    con = duckdb.connect()
    con.execute("create table approvals (discount_amount decimal(12,2), approved_at date)")
    con.execute("insert into approvals values (460000, '2026-06-01'), (510000, '2026-06-01')")
    params = {"from": dt.date(2025, 11, 1), "to": dt.date(2026, 11, 1)}
    assert con.execute(t["sql"], params).fetchall() == [(1, 1, 2)]


@pytest.mark.parametrize("kind", ["postgres", "mysql", "gsheets"])
def test_bins_are_the_threshold_query_with_counts_per_band(kind):
    from othor.ontology.compiler.catalog import DIALECT

    t = _compiled(kind)
    got = threshold_bins(t["sql"], DIALECT[kind], t["limit"], t["band"])
    assert got is not None
    sql, first, bands = got
    assert first == Decimal(100000) and len(bands) == 14
    assert bands[7] == (Decimal(450000), Decimal(500000))  # the band just under the limit
    assert bands[8] == (Decimal(500000), Decimal(550000))  # just over it
    # everything after the select list is the threshold query's own text
    assert sql.partition("\nFROM ")[2] == t["sql"].partition("\nFROM ")[2]
    assert "COUNT(*)" not in sql and "approver_email" not in sql
    assert sql.count("SUM(") == 14


def test_bins_count_what_the_threshold_counts_on_duckdb():
    # DuckDB won't subtract two quoted numbers ('500000' - '50000'), so the limit is a number
    # here (the bins themselves are always written as numbers)
    t = _compiled("gsheets", limit=500000, band=50000)
    sql, _first, bands = threshold_bins(t["sql"], "duckdb", t["limit"], t["band"])
    con = duckdb.connect()
    con.execute(
        "create table approvals (discount_amount decimal(12,2), approved_at date, "
        "approver_email varchar)"
    )
    amounts = [120000, 455000, 460000, 499999, 500000, 549999, 760000, 90000, 470000]
    day = dt.date(2026, 6, 1)
    for a in amounts:
        con.execute("insert into approvals values (?, ?, 'x@y')", [a, day])
    con.execute("insert into approvals values (480000, '2024-01-01', 'x@y')")  # outside dates
    params = {"from": dt.date(2025, 11, 1), "to": dt.date(2026, 11, 1)}
    (row,) = con.execute(sql, params).fetchall()
    (thr,) = con.execute(t["sql"], params).fetchall()
    want = [sum(1 for a in amounts if lo <= a < hi) for lo, hi in bands]
    assert list(row) == want
    assert (row[7], row[8]) == (thr[0], thr[1]) == (4, 2)  # the bands the check tests


def test_a_query_that_does_not_rebuild_exactly_gives_no_bins():
    t = _compiled("postgres")
    bent = t["sql"].replace("50000", "40000", 1)
    assert threshold_bins(bent, "postgres", t["limit"], t["band"]) is None
    assert threshold_bins("SELECT 1", "postgres", "1", "1") is None
    assert threshold_bins(t["sql"], "postgres", t["limit"], "0") is None
