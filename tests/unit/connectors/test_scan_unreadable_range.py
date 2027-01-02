# SPDX-License-Identifier: Apache-2.0
"""#293: a date column the driver can't hold (60 rows dated 10000-02-11) raised `DataError` in the
scan's statistics query and the whole scan failed, the source stuck at 'scanning'. The column's
range is left out, marked unreadable, and the rest of the table is scanned."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.sql import scan as sc
from othor.connectors.sql.engine import SqlCreds
from othor.connectors.sql.query_log import QueryLog


class _Log(QueryLog):
    def run(self, conn: sa.Connection, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        if 'min("valid_to")' in sql:  # as psycopg does on reading a date past 9999
            raise sa.exc.DataError(sql, {}, ValueError("date too large"))
        return super().run(conn, sql, params)


class _MaxLog(QueryLog):
    def __init__(self, row_count: int, max_val: Any) -> None:
        super().__init__()
        self.row_count = row_count
        self.max_val = max_val

    def run(self, conn: sa.Connection, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        if "SELECT count(*) FROM" in sql and "DISTINCT" not in sql:
            return [(self.row_count,)]
        return [(self.row_count, self.row_count, 1, None, self.max_val)]


def test_a_date_out_of_range_skips_its_range_not_the_scan() -> None:
    eng = sa.create_engine("sqlite://")
    with eng.begin() as conn:
        conn.execute(sa.text("CREATE TABLE price_list (amount NUMERIC, valid_to DATE, sold DATE)"))
        conn.execute(
            sa.text("INSERT INTO price_list VALUES (10, '2026-01-01', '2026-10-01')"),
        )
    creds = SqlCreds("postgresql", "h", 5432, "d", "u", "p")
    cat = sc.Catalog(tables={}, estimates={}, updated={})
    cols = [("amount", "numeric"), ("valid_to", "date"), ("sold", "date")]
    with eng.connect() as conn:
        got = sc.scan_table(
            conn, creds, cat, "main", "price_list", cols, _Log(), dt.date(2026, 11, 1)
        )
    by = {c.name: c.stats for c in got.columns}
    assert got.row_count == 1
    assert by["valid_to"].get("unreadable") == "range" and by["valid_to"]["min"] is None
    assert by["sold"]["max"] is not None and "unreadable" not in by["sold"]
    assert by["amount"]["min"] is not None


@pytest.mark.parametrize(
    ("dialect", "col_type", "row_count", "max_val", "expected_newest"),
    [
        ("postgresql", "date", 1, dt.date(2026, 10, 1), dt.date(2026, 10, 1)),
        (
            "postgresql",
            "timestamp without time zone",
            1,
            dt.datetime(2026, 10, 1, 12, 30),
            dt.date(2026, 10, 1),
        ),
        ("mysql", "date", 1, "2026-10-01", dt.date(2026, 10, 1)),
        ("mysql", "datetime", 1, "2026-10-01T12:30:00", dt.date(2026, 10, 1)),
        ("postgresql", "date", 1, None, None),
        ("postgresql", "date", 0, None, None),
        ("mysql", "date", 1, "0000-00-00", None),
        ("mysql", "datetime", 1, "0000-00-00 00:00:00", None),
        ("postgresql", "date", 1, "infinity", None),
        ("postgresql", "date", 1, "-infinity", None),
        ("postgresql", "date", 1, "2026-01-01 BC", None),
    ],
)
def test_scan_table_handles_valid_and_non_iso_max_dates(
    dialect: str,
    col_type: str,
    row_count: int,
    max_val: Any,
    expected_newest: dt.date | None,
) -> None:
    """#421: valid date/timestamp max values set newest_date; non-ISO strings are skipped."""
    creds = SqlCreds(dialect, "h", 5432 if dialect == "postgresql" else 3306, "d", "u", "p")
    cat = sc.Catalog(tables={}, estimates={}, updated={})
    got = sc.scan_table(
        None,  # type: ignore[arg-type]
        creds,
        cat,
        "erp_db",
        "orders",
        [("sold_date", col_type)],
        _MaxLog(row_count, max_val),
        dt.date(2026, 11, 1),
    )
    assert got.row_count == row_count
    assert got.newest_date == expected_newest


def test_non_iso_max_date_does_not_hide_valid_date_column() -> None:
    class _TwoColLog(QueryLog):
        def run(
            self, conn: sa.Connection, sql: str, params: dict[str, Any] | None = None
        ) -> list[Any]:
            if "SELECT count(*) FROM" in sql and "DISTINCT" not in sql:
                return [(1,)]
            return [(1, 1, 1, None, "0000-00-00", 1, 1, None, "2026-10-01")]

    creds = SqlCreds("mysql", "h", 3306, "d", "u", "p")
    cat = sc.Catalog(tables={}, estimates={}, updated={})
    got = sc.scan_table(
        None,  # type: ignore[arg-type]
        creds,
        cat,
        "erp_db",
        "orders",
        [("zero_date", "date"), ("sold_date", "date")],
        _TwoColLog(),
        dt.date(2026, 11, 1),
    )
    assert got.newest_date == dt.date(2026, 10, 1)
