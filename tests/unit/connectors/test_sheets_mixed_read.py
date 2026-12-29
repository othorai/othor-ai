# SPDX-License-Identifier: Apache-2.0
"""#202 and #203 (tester, 29 Nov 2026, a Google Sheets source): after the sheet was edited, the
invoices tab kept its old row count (the scan's last row was kept, so added rows were never
read) and the source still said Healthy; a date column that came to mix in text was stored as
text, so the night's `CAST(... AS DATE)` failed with "ConversionException", which the "Source
not read" email showed as the reason. Read through the Sheets stand-in, no network."""

from __future__ import annotations

import datetime as dt
import json
import uuid

import duckdb
import pytest
import sqlalchemy as sa

from othor.connectors.models import SheetTab, Source
from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import header_fingerprint
from othor.connectors.sheets.read import duckdb_table, read_tabs
from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from othor.engine import reasons
from othor.web.sources_view import status_of

NOW = dt.datetime(2026, 11, 30, 20, 30, tzinfo=dt.UTC)
FILE = "staples-books"
HEAD = ["Invoice no", "Invoice date", "Amount (₹)", "Status"]


def _rows(n: int, start: int = 0) -> list[list[str]]:
    day = dt.date(2026, 6, 1)
    return [
        [
            f"INV-{i:05d}",
            (day + dt.timedelta(days=i % 150)).strftime("%d-%m-%Y"),
            f"{1000 + i * 7.5:.2f}",
            "Paid" if i % 3 else "Open",
        ]
        for i in range(start, start + n)
    ]


def _sheet(values: list[list[str]]) -> dict:
    return {"properties": {"title": "Invoices", "sheetId": 1}, "values": values, "merges": []}


def _write(folder, values: list[list[str]], *other_tabs: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "auth.json").write_text(json.dumps({"account": "owner@staples.example"}))
    doc = {
        "spreadsheetId": FILE,
        "properties": {"title": "Books"},
        "sheets": [_sheet(values), *other_tabs],
    }
    (folder / f"{FILE}.json").write_text(json.dumps(doc))


@pytest.fixture
def world(session_factory, two_companies, tmp_path, db_url):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")  # type: ignore[call-arg]
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    folder = settings.sample_dir / "sheets"
    first = [HEAD, *_rows(50)]
    _write(folder, first)
    # the tab as the scan confirmed it: its last row stored, its columns' kinds on its shape
    shape = detect(_sheet(first), today=NOW.date())
    assert [c.kind for c in shape.columns] == ["text", "date", "number", "text"]
    with session_factory() as s, tenant_scope(cid):
        src = Source(
            company_id=cid,
            workspace_id=cid,
            kind="gsheets",
            name="Books",
            status="connected",
            config={"files": [{"id": FILE, "title": "Books"}]},
        )
        s.add(src)
        s.flush()
        tab = SheetTab(
            company_id=cid,
            workspace_id=cid,
            source_id=src.id,
            spreadsheet_id=FILE,
            spreadsheet_title="Books",
            tab_name="Invoices",
            selected=True,
            status="confirmed",
            confirmed_by="scan",
            header_row=shape.header_row,
            last_row=shape.last_row,
            shape={
                "last_row": shape.last_row,
                "columns": [{"header": c.header, "kind": c.kind} for c in shape.columns],
            },
            header_fingerprint=header_fingerprint(shape),
        )
        s.add(tab)
        s.commit()
        ids = (src.id, tab.id)
    return settings, key, folder, cid, ids


def _read(session_factory, world):
    settings, key, _folder, cid, (sid, _tid) = world
    with tenant_scope(cid):
        return read_tabs(settings, session_factory, key, sid, lambda: NOW)


def _table(world, session_factory):
    settings, _key, _folder, cid, (_sid, tid) = world
    with session_factory() as s, tenant_scope(cid):
        tab = s.scalars(sa.select(SheetTab).where(SheetTab.id == tid)).one()
        return settings.analytics_path(cid), duckdb_table(tab)


def test_added_rows_and_mixed_cells_are_read_and_said(session_factory, world):
    _settings, _key, folder, cid, (sid, _tid) = world
    assert _read(session_factory, world).rows == 50

    # the owner edits the sheet: 28 rows added, and text typed into the date and amount columns
    # of many rows (more than a fifth, so the column alone would no longer look like dates)
    rows = _rows(78)
    for i in range(0, 78, 3):
        rows[i][1] = "pending" if i % 2 else "29-Nov-2026"
    rows[5][2], rows[6][2] = "TBD", "-"
    _write(folder, [HEAD, *rows])

    got = _read(session_factory, world)
    assert got.ok and got.rows == 78  # every row in the sheet, none dropped (#202)

    path, table = _table(world, session_factory)
    con = duckdb.connect(str(path), read_only=True)
    try:
        types = {r[0]: r[1] for r in con.execute(f'DESCRIBE "{table}"').fetchall()}
        assert types["invoice_date"] == "DATE"  # kept as confirmed (#203)
        n, dated = con.execute(
            f'SELECT count(*), count(CAST(invoice_date AS DATE)) FROM "{table}"'
        ).fetchone()
    finally:
        con.close()
    assert n == 78 and dated == 78 - 26

    # health: not Healthy, said in plain words, no value from the sheet
    with session_factory() as s, tenant_scope(cid):
        src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
        assert status_of(src) == ("Partly read", "warn")
        lines = src.health["problem"]["lines"]
    text = " ".join(lines)
    assert "26 cells in Invoice date on the Invoices tab aren’t a date" in text
    assert "1 cell in Amount (₹) on the Invoices tab isn’t a number" in text
    for value in ("29-Nov-2026", "pending", "TBD"):
        assert value not in text
    assert "Exception" not in text and "Error" not in text

    # fixed in the sheet: the next read is clean and the source is Healthy again
    _write(folder, [HEAD, *_rows(80)])
    assert _read(session_factory, world).rows == 80
    with session_factory() as s, tenant_scope(cid):
        src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
        assert "problem" not in src.health
        assert status_of(src) == ("Healthy", "ok")


@pytest.mark.parametrize("shortened", [[["Archive"]], []], ids=["title-only", "empty"])
def test_missing_saved_header_keeps_last_copy_and_reads_next_tab(session_factory, world, shortened):
    settings, _key, folder, cid, (sid, _tid) = world
    # Archive sorts before Invoices, and its confirmed header is on the second row.
    archive = _sheet([["Archive"], HEAD, *_rows(5)])
    archive["properties"] = {"title": "Archive", "sheetId": 2}
    shape = detect(archive, today=NOW.date())
    assert shape.header_row == 2
    with session_factory() as s, tenant_scope(cid):
        tab = SheetTab(
            company_id=cid,
            workspace_id=cid,
            source_id=sid,
            spreadsheet_id=FILE,
            spreadsheet_title="Books",
            tab_name="Archive",
            sheet_id=2,
            status="confirmed",
            header_row=shape.header_row,
            header_fingerprint=header_fingerprint(shape),
        )
        s.add(tab)
        s.flush()
        tid, table = tab.id, duckdb_table(tab)
        s.commit()

    _write(folder, [HEAD, *_rows(10)], archive)
    assert _read(session_factory, world).rows == 15

    _write(folder, [HEAD, *_rows(12)], {**archive, "values": shortened})
    got = _read(session_factory, world)
    assert got.ok and got.skipped == ["Archive"]
    assert got.tabs == 1 and got.rows == 12
    with duckdb.connect(str(settings.analytics_path(cid)), read_only=True) as con:
        assert con.execute(f'SELECT count(*) FROM "{table}"').fetchone() == (5,)

    # The owner restores the header and confirms the tab again.
    _write(folder, [HEAD, *_rows(12)], archive)
    with session_factory() as s, tenant_scope(cid):
        tab = s.scalars(sa.select(SheetTab).where(SheetTab.id == tid)).one()
        assert tab.status == "needs_check"
        tab.status = "confirmed"
        s.commit()
    got = _read(session_factory, world)
    assert got.tabs == 2 and got.rows == 17 and not got.skipped


def test_a_last_row_the_owner_chose_stays(session_factory, world):
    from othor.core.events import record_event

    _settings, _key, folder, cid, (_sid, tid) = world
    with session_factory() as s, tenant_scope(cid):
        record_event(
            s,
            actor=str(uuid.uuid4()),
            action="sheet_tab.shape_changed",
            object_type="sheet_tab",
            object_id=tid,
            before={"header_row": 1, "last_row": 51},
            after={"header_row": 1, "last_row": 41},
        )
        tab = s.scalars(sa.select(SheetTab).where(SheetTab.id == tid)).one()
        tab.last_row = 41
        s.commit()
    _write(folder, [HEAD, *_rows(60)])
    assert _read(session_factory, world).rows == 40  # rows 2–41, as the owner chose


def test_reasons_are_plain_words() -> None:
    conv = duckdb.ConversionException("Could not convert string 'pending' to DATE")
    assert reasons.plain_reason(conv) == reasons.MIXED
    assert "couldn’t be worked out" in reasons.MIXED
    # a reason stored as a class name by a run before the fix
    assert reasons.plain("ConversionException") == reasons.MIXED
    assert reasons.plain("duckdb.ConversionException") == reasons.MIXED
    assert reasons.plain("OperationalError") == reasons.NO_ANSWER
    assert reasons.plain("SomethingNewError") == reasons.ERROR
    assert reasons.plain("Google access expired or was revoked") == (
        "Google access expired or was revoked"
    )


def test_source_not_read_email_says_it_plainly() -> None:
    from othor.core.models import Company
    from othor.mail import alerts

    co = Company(slug="staples", name="Staples", timezone="Asia/Kolkata")
    st = Settings(_env_file=None, base_domain="othor.ai", mail_from_domain="othor.ai")  # type: ignore[call-arg]
    m = alerts.source_stale(
        st,
        co,
        to="owner@staples.example",
        source="Google Sheets",
        source_id=None,
        reason="ConversionException",
        run_number=3,
        run_date=dt.date(2026, 11, 29),
        ended_at=NOW,
        brief_time="06:00",
    )
    assert "ConversionException" not in m.text and "ConversionException" not in m.html
    assert reasons.MIXED in m.text


def test_suggest_distribution_survives_text_in_a_date_column() -> None:
    """The help counts' date (#203: "suggest distribution skipped: ConversionException")."""
    from types import SimpleNamespace

    from sqlglot import exp

    from othor.engine.suggest_facts import _as_date

    d = _as_date(SimpleNamespace(dialect="duckdb"), exp.column("invoice_date", quoted=True))
    sql = exp.select(exp.Count(this=d), exp.Min(this=d.copy())).from_("t").sql("duckdb")
    con = duckdb.connect()
    try:
        con.execute(
            "CREATE TABLE t AS SELECT * FROM (VALUES ('2026-11-01'), ('pending')) v(invoice_date)"
        )
        assert con.execute(sql).fetchone() == (1, dt.date(2026, 11, 1))
    finally:
        con.close()
    pg = _as_date(SimpleNamespace(dialect="postgres"), exp.column("d"))
    assert isinstance(pg, exp.Cast) and not isinstance(pg, exp.TryCast)
