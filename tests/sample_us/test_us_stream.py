# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's morning reload (docs/plans/sample-signup.md), tested as Indigo's demo stream is
(tests/sample_company/test_demo_stream.py): the nights the server loads never move, each night's
data extends the one before, `scripts/us_nights.py` makes only what is missing, and the server's
sample-load.sh restores the US stream into its own databases with the read-only role's grants."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import pytest

from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.generate import UsCompany, generate

D = dt.date
ROOT = Path(__file__).resolve().parents[2]
# The US stream's nights pinned (the first week the server loads, and three later): a dump handed
# to the server can never change; a plant that would move one moves instead. Add each night here
# once its dump is handed over.
PINNED = json.loads((ROOT / "tests/fixtures/sample_us/hashes_us_stream.json").read_text())
# the nights script and the server's load script stay private (scripts/export_public.py): in the
# public tree these tests have nothing to test
needs_nights = pytest.mark.skipif(
    not (ROOT / "scripts/us_nights.py").exists(), reason="scripts/us_nights.py isn't in this tree"
)
needs_host = pytest.mark.skipif(
    not (ROOT / "deploy/aws/host/sample-load.sh").exists(),
    reason="the server's sample-load.sh isn't in this tree",
)


@pytest.mark.parametrize("day", sorted(PINNED))
def test_the_us_stream_does_not_move(day: str) -> None:
    assert generate(as_of=D.fromisoformat(day)).data_hash() == PINNED[day], day


# History tables: (source, table, columns that may change after a row is visible): a payment on a
# receivable, an order invoiced, a shipment delivered.
HISTORY = (
    ("erp", "invoices", ()),
    ("erp", "invoice_lines", ()),
    ("erp", "credit_memos", ()),
    ("erp", "gl_entries", ()),
    ("erp", "bank_ledger", ()),
    ("erp", "receivables", ("paid_amount", "paid_date", "status")),
    ("dw", "fact_invoice", ()),
    ("dw", "fact_order", ("status", "invoice_no")),
    ("dw", "fact_shipment", ("delivered_at", "delivered_date")),
)


def _table(c: UsCompany, src: str, name: str) -> pd.DataFrame:
    return c.erp[name] if src == "erp" else c.dw["dw"][name]


def _rows(df: pd.DataFrame, drop: tuple[str, ...]) -> set[tuple[str, ...]]:
    df = df.drop(columns=[c for c in drop if c in df.columns])
    return set(df.astype(str).itertuples(index=False, name=None))


PAIRS = (
    (D(2026, 12, 13), D(2026, 12, 14)),
    (D(2026, 12, 14), D(2026, 12, 21)),
    (D(2027, 1, 31), D(2027, 2, 1)),
    (D(2027, 3, 31), co.END + dt.timedelta(days=1)),
)


@pytest.mark.parametrize(("a", "b"), PAIRS)
def test_each_night_extends_the_one_before(a: D, b: D) -> None:
    ca, cb = generate(as_of=a), generate(as_of=b)
    for src, name, free in HISTORY:
        before, after = _table(ca, src, name), _table(cb, src, name)
        lost = _rows(before, free) - _rows(after, free)
        assert not lost, (a, b, name, sorted(lost)[:3])
        assert len(after) >= len(before), (a, b, name)


@needs_nights
def test_the_last_load_date_is_the_day_after_the_data_ends() -> None:
    from scripts import us_nights

    assert D(2027, 4, 1) == us_nights.LAST
    generate(as_of=us_nights.LAST)  # the last night still loads
    with pytest.raises(ValueError):
        generate(as_of=us_nights.LAST + dt.timedelta(days=1))


@needs_nights
def test_only_the_missing_nights_are_made(tmp_path: Path) -> None:
    from scripts import us_nights

    done = tmp_path / "2026-12-15"
    done.mkdir()
    for f in us_nights.FILES:
        (done / f).write_bytes(b"x")
    half = tmp_path / "2026-12-16"
    half.mkdir()
    (half / us_nights.FILES[0]).write_bytes(b"x")  # a night cut short: made again
    first, last = D(2026, 12, 14), D(2026, 12, 17)
    assert us_nights.nights(tmp_path, first, last) == [
        D(2026, 12, 14),
        D(2026, 12, 16),
        D(2026, 12, 17),
    ]
    assert len(us_nights.nights(tmp_path, first, last, again=True)) == 4
    with pytest.raises(SystemExit):
        us_nights.nights(tmp_path, first, us_nights.LAST + dt.timedelta(days=1))


@needs_host
def test_the_server_loads_the_us_stream_into_its_own_databases() -> None:
    sh = (ROOT / "deploy/aws/host/sample-load.sh").read_text()
    assert 'load /opt/othor/sample/us-nights sunnyoak_dw sunnyoak_erp us "dw, public"' in sh
    # Indigo's streams unchanged; the read-only role reads the US warehouse's two schemas again
    # after each restore (the dump drops and recreates them), and nothing else is granted
    assert "load /opt/othor/sample/nights sales_dw erp_db shared" in sh
    assert "load /opt/othor/sample/demo-nights sales_dw_demo erp_db_demo demo" in sh
    assert 'schemas="${5:-public, sales_dw}"' in sh
    grants = [ln for ln in sh.splitlines() if "GRANT" in ln]
    assert grants and all("othor_ro" in ln and "INSERT" not in ln for ln in grants)
    assert "set -euo pipefail" in sh and 'if [ -f "$dir/loaded" ]' in sh  # once a night
