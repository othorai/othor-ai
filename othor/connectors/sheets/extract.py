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
    order_years,
    parse_date,
    parse_number,
    row_years,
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
    row_year = _row_years(grid, s, rows, today, fy is not None)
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
                if f in _YEARLESS and fy is not None and r not in row_year:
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


def _row_years(
    grid: list[list[str]], s: TabShape, rows: list[int], today: dt.date | None, hinted: bool
) -> dict[int, int]:
    """Each row's year for dates written without one: the row's own dated cell ("Oct 2026"),
    else, with no year in the tab's title, the tab's order (`detect.order_years`)."""
    dated = [i for i, c in enumerate(s.columns) if c.kind == "date"]
    out = row_years(grid, rows, dated)
    if hinted:
        return out
    for i, c in enumerate(s.columns):
        if c.kind == "date" and set(c.date_formats) & _YEARLESS:
            years, _ = order_years(grid, rows, i, out, today or dt.date.today())
            out = {**years, **out}
            break
    return out


def _decimal_type(series: pd.Series[Any]) -> str | None:
    """Return a DuckDB DECIMAL(width, scale) covering every Decimal in `series` (#365), or None."""
    if series.dtype != object:
        return None
    max_int = 0
    max_scale = 0
    seen = False
    for v in series:
        if v is None or pd.isna(v):
            continue
        if not isinstance(v, Decimal) or not v.is_finite():
            return None
        seen = True
        _, digits, exp = v.normalize().as_tuple()
        assert isinstance(exp, int)
        scale = max(0, -exp)
        int_digits = max(1, len(digits) + exp)
        if int_digits > max_int:
            max_int = int_digits
        if scale > max_scale:
            max_scale = scale
    if not seen:
        return None
    width = max_int + max_scale
    return f"DECIMAL({width}, {max_scale})" if width <= 38 else None


def load_duckdb(path: Path, table: str, df: pd.DataFrame) -> int:
    """Replace one tab's table in the company's analytics store. Returns rows written."""
    import duckdb

    path.parent.mkdir(parents=True, exist_ok=True)
    q = '"' + table.replace('"', '""') + '"'
    # DuckDB's pandas scanner infers DECIMAL(p, s) from a sample (~1,000 rows), so a larger value
    # outside the sample fails and extra decimals are rounded silently (#365). Pass Decimal columns
    # as fixed-point text and CAST to a DECIMAL sized across every row instead.
    dec_types = {col: t for col in df.columns if (t := _decimal_type(df[col])) is not None}
    incoming = df
    if dec_types:
        incoming = df.copy()
        for col in dec_types:
            incoming[col] = incoming[col].map(
                lambda v: None if v is None or pd.isna(v) else format(v, "f")
            )
    select_exprs = [
        (
            f'CAST("{str(col).replace(chr(34), chr(34) * 2)}" AS {dec_types[col]}) '
            f'AS "{str(col).replace(chr(34), chr(34) * 2)}"'
            if col in dec_types
            else f'"{str(col).replace(chr(34), chr(34) * 2)}"'
        )
        for col in df.columns
    ]
    select_sql = ", ".join(select_exprs) if select_exprs else "*"
    con = duckdb.connect(str(path))
    try:
        con.register("incoming", incoming)
        con.execute(f"CREATE OR REPLACE TABLE {q} AS SELECT {select_sql} FROM incoming")  # noqa: S608
        con.unregister("incoming")
        n = con.execute(f"SELECT count(*) FROM {q}").fetchone()  # noqa: S608
        return int(n[0]) if n else 0
    finally:
        con.close()
