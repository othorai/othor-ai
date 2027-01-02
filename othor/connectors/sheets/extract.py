# SPDX-License-Identifier: Apache-2.0
"""Read a tab with its confirmed shape into typed columns (docs/05 "Nightly", 10c).

Totals, titles, blank columns and notes are left out. Merged numbers count once, while merged
text and dates fill down. Each date uses its cell's format. Amounts under "(₹ L)" or "(₹ Cr)"
headers are converted to rupees with Decimal arithmetic (same inputs, same numbers).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from othor.connectors.sheets.detect import (
    _YEARLESS,
    UNIT_FACTOR,
    TabShape,
    _grid,
    blankish,
    cell_format,
    fiscal_date,
    nearest_date,
    order_years,
    parse_date,
    parse_number,
    row_dates,
    title_fiscal_year,
)

_UNIT_TEXT = re.compile(r"\s*\([^)]*\)\s*")


def column_name(header: str) -> str:
    """'Value (₹ L)' → 'value', 'Expected invoice' → 'expected_invoice'."""
    base = _UNIT_TEXT.sub(" ", header).strip().lower()
    base = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return base or "column"


def header_fingerprint(s: TabShape) -> str:
    """Changes when a column is renamed, added, removed or moved, or the header row moves."""
    parts = [f"h{s.header_row}"] + [f"{c.letter}={c.header}" for c in s.columns if c.header]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _decimal(v: float | None, raw: str) -> Decimal | None:
    if v is None:
        return None
    # from the cell text, not the float, so 21.6 stays exactly 21.6; the sign is `parse_number`'s
    d = abs(Decimal(re.sub(r"[₹$€,()%\s]", "", raw.strip().replace("−", "-"))))
    return -d if v < 0 else d


def extract(
    sheet: dict[str, Any],
    s: TabShape,
    *,
    skip: set[str] | frozenset[str] = frozenset(),
    today: dt.date | None = None,
    fy_start_month: int = 4,
) -> pd.DataFrame:
    """The tab's table, typed. `skip`: headers left out (personal columns); `today`: the
    run's date, for dates written without a year (never the wall clock in a run);
    `fy_start_month`: the company's, for those dates under a title like "FY27" (#295)."""
    return extract_counted(sheet, s, skip=skip, today=today, fy_start_month=fy_start_month)[0]


def extract_counted(
    sheet: dict[str, Any],
    s: TabShape,
    *,
    skip: set[str] | frozenset[str] = frozenset(),
    today: dt.date | None = None,
    fy_start_month: int = 4,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """`extract`, and per column header the cells that don't fit the column's kind (text in a
    date or number column, #203): each is read as empty, its row kept, and the count reported
    on the source's health, never a value."""
    if s.kind != "table" or s.first_row is None or s.last_row is None:
        raise ValueError(f"tab {s.tab!r} has no table to read ({s.kind})")
    grid = _grid(sheet)
    fy = title_fiscal_year(grid, s.title_rows)
    year = (today or dt.date.today()).year
    rows = [r - 1 for r in range(s.first_row, s.last_row + 1) if r not in s.total_rows]
    fill = {(letter, row) for letter, row in s.filled_down}
    dated = {i: c.date_formats for i, c in enumerate(s.columns) if c.kind == "date"}
    row_date = row_dates(grid, rows, dated)
    row_year = {} if fy is not None else _tab_years(grid, s, rows, row_date, today)
    out: dict[str, list[Any]] = {}
    unread: dict[str, int] = {}
    used: set[str] = set()
    for idx, c in enumerate(s.columns):
        if c.kind == "blank" or c.letter in s.notes_cols or c.header in skip:
            continue
        name = column_name(c.header)
        while name in used:
            name += "_2"
        used.add(name)
        values: list[Any] = []
        prev: Any = None
        for r in rows:
            raw = grid[r][idx] if idx < len(grid[r]) else ""
            if (c.letter, r + 1) in fill and not raw.strip():
                values.append(prev)
                continue
            if blankish(raw):
                v: Any = None
            elif c.kind == "date":
                f = cell_format(raw, c.date_formats)
                if f in _YEARLESS and r in row_date:
                    v = nearest_date(raw, f, row_date[r])
                elif f in _YEARLESS and fy is not None:
                    v = fiscal_date(raw, f, fy, fy_start_month)
                else:
                    v = parse_date(raw, f, year=row_year.get(r, year)) if f else None
                if v is None:
                    unread[c.header] = unread.get(c.header, 0) + 1
            elif c.kind == "number":
                v = _decimal(parse_number(raw), raw)
                if v is None:
                    unread[c.header] = unread.get(c.header, 0) + 1
                elif c.unit in UNIT_FACTOR:
                    v = v * UNIT_FACTOR[c.unit]
            else:
                v = raw.strip()
            values.append(v)
            prev = v
        out[name] = values
    return pd.DataFrame(out), unread


def _tab_years(
    grid: list[list[str]],
    s: TabShape,
    rows: list[int],
    known: dict[int, dt.date],
    today: dt.date | None,
) -> dict[int, int]:
    """The year of each row with no full date of its own, from the tab's order
    (`detect.order_years`)."""
    for i, c in enumerate(s.columns):
        if c.kind == "date" and set(c.date_formats) & _YEARLESS:
            return order_years(grid, rows, i, known, today or dt.date.today())[0]
    return {}


def load_duckdb(path: Path, table: str, df: pd.DataFrame) -> int:
    """Replace one tab's table in the company's analytics store. Returns rows written."""
    import duckdb

    path.parent.mkdir(parents=True, exist_ok=True)
    q = '"' + table.replace('"', '""') + '"'
    con = duckdb.connect(str(path))
    try:
        con.register("incoming", df)
        con.execute(f"CREATE OR REPLACE TABLE {q} AS SELECT * FROM incoming")  # noqa: S608
        con.unregister("incoming")
        n = con.execute(f"SELECT count(*) FROM {q}").fetchone()  # noqa: S608
        return int(n[0]) if n else 0
    finally:
        con.close()
