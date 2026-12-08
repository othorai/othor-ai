# SPDX-License-Identifier: Apache-2.0
"""#293: a date column the driver can't hold (60 rows dated 10000-02-11) raised `DataError` in the
scan's statistics query and the whole scan failed, the source stuck at 'scanning'. The column's
range is left out, marked unreadable, and the rest of the table is scanned."""

from __future__ import annotations

import datetime as dt
from typing import Any

import sqlalchemy as sa

from othor.connectors.sql import scan as sc
from othor.connectors.sql.engine import SqlCreds
from othor.connectors.sql.query_log import QueryLog


class _Log(QueryLog):
    def run(self, conn: sa.Connection, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        if 'min("valid_to")' in sql:  # as psycopg does on reading a date past 9999
            raise sa.exc.DataError(sql, {}, ValueError("date too large"))
        return super().run(conn, sql, params)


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
