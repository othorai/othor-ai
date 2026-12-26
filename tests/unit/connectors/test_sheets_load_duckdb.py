# SPDX-License-Identifier: Apache-2.0
"""#365: DuckDB's pandas scanner infers DECIMAL(p, s) from a sample (~1,000 rows), so a larger
value outside the sample fails and late decimals (paise) are rounded silently."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd

from othor.connectors.sheets.extract import load_duckdb


def test_large_amount_outside_sample_loads_exactly(tmp_path: Path) -> None:
    amounts = [Decimal(5000)] * 5000
    amounts[1234] = Decimal(1250000)
    df = pd.DataFrame({"amount": amounts})
    db = tmp_path / "sheets.duckdb"

    assert load_duckdb(db, "t", df) == 5000
    assert df["amount"].iloc[0] == Decimal(5000)  # caller's DataFrame untouched

    with duckdb.connect(str(db), read_only=True) as con:
        col_type = con.execute("DESCRIBE t").fetchone()
        row = con.execute("SELECT max(amount), sum(amount) FROM t").fetchone()
    assert col_type is not None and col_type[1] == "DECIMAL(7,0)"
    assert row == (Decimal(1250000), sum(amounts))


def test_late_paise_are_not_rounded(tmp_path: Path) -> None:
    amounts = [Decimal(5000)] * 5000
    amounts[1800] = Decimal("100.50")
    amounts[3200] = Decimal("200.75")
    amounts[4999] = Decimal("300.25")
    df = pd.DataFrame({"amount": amounts})
    db = tmp_path / "paise.duckdb"

    assert load_duckdb(db, "t", df) == 5000
    with duckdb.connect(str(db), read_only=True) as con:
        col_type = con.execute("DESCRIBE t").fetchone()
        total = con.execute("SELECT sum(amount) FROM t").fetchone()
    assert col_type is not None and col_type[1] == "DECIMAL(6,2)"
    assert total == (sum(amounts),)


def test_handles_nulls_negatives_scientific_and_mixed_columns(tmp_path: Path) -> None:
    amounts: list[Decimal | None] = [Decimal(100)] * 2500
    amounts[1500] = None
    amounts[1600] = Decimal("-45.125")
    amounts[1700] = Decimal("1E+5")
    df = pd.DataFrame({"amount": amounts, "note": ["ok"] * 2500})
    db = tmp_path / "mixed.duckdb"

    assert load_duckdb(db, "t", df) == 2500
    with duckdb.connect(str(db), read_only=True) as con:
        cols = {r[0]: r[1] for r in con.execute("DESCRIBE t").fetchall()}
        got = con.execute(
            "SELECT count(*), count(amount), min(amount), max(amount) FROM t"
        ).fetchone()
    assert cols["amount"] == "DECIMAL(9,3)"
    assert cols["note"] == "VARCHAR"
    assert got == (2500, 2499, Decimal("-45.125"), Decimal("100000.000"))
