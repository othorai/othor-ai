# SPDX-License-Identifier: Apache-2.0
"""#331: Google Sheets reads interpret yearless dates against the company's local calendar date
(`company.timezone`), not UTC, and keep one reference date across detection, extraction and
every tab in the read."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import duckdb
import pytest

from othor.connectors.models import SheetTab, Source
from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import header_fingerprint
from othor.connectors.sheets.read import duckdb_table, read_tabs
from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.models import Company
from othor.core.tenancy import tenant_scope

FILE = "orders-book"


def _sheet(title: str, rows: list[list[str]], *, title_row: str | None = None) -> dict[str, Any]:
    values: list[list[str]] = []
    if title_row is not None:
        values.append([title_row, ""])
    values.extend(rows)
    return {"properties": {"title": title, "sheetId": 1}, "values": values, "merges": []}


def _read_dates(
    session_factory,
    cid,
    tmp_path,
    *,
    timezone: str,
    now: dt.datetime | list[dt.datetime],
    sheets: list[dict[str, Any]],
) -> dict[str, list[str | None]]:
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")  # type: ignore[call-arg]
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    folder = settings.sample_dir / "sheets"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "auth.json").write_text(json.dumps({"account": "owner@example.test"}))
    doc = {"spreadsheetId": FILE, "properties": {"title": "Orders"}, "sheets": sheets}
    (folder / f"{FILE}.json").write_text(json.dumps(doc))

    tables: dict[str, str] = {}
    with session_factory() as s, tenant_scope(cid):
        co = s.get_one(Company, cid)
        co.timezone = timezone
        src = Source(
            company_id=cid,
            workspace_id=cid,
            kind="gsheets",
            name="Orders",
            status="connected",
            config={"files": [{"id": FILE, "title": "Orders"}]},
        )
        s.add(src)
        s.flush()
        for idx, sheet in enumerate(sheets, start=1):
            tab_name = sheet["properties"]["title"]
            # Only header, kind and fingerprint are used to register the confirmed tab.
            shape = detect(sheet, today=dt.date(2026, 12, 26))
            tab = SheetTab(
                company_id=cid,
                workspace_id=cid,
                source_id=src.id,
                spreadsheet_id=FILE,
                spreadsheet_title="Orders",
                tab_name=tab_name,
                sheet_id=idx,
                selected=True,
                status="confirmed",
                confirmed_by="owner",
                header_row=shape.header_row,
                last_row=shape.last_row,
                shape={"columns": [{"header": c.header, "kind": c.kind} for c in shape.columns]},
                header_fingerprint=header_fingerprint(shape),
            )
            s.add(tab)
            s.flush()
            tables[tab_name] = duckdb_table(tab)
        s.commit()
        sid = src.id

    if isinstance(now, list):
        calls = iter(now)
        last = now[-1]

        def clock() -> dt.datetime:
            return next(calls, last)
    else:
        clock = lambda: now  # noqa: E731

    with tenant_scope(cid):
        got = read_tabs(settings, session_factory, key, sid, clock)
    assert got.ok and got.tabs == len(sheets) and not got.skipped

    out: dict[str, list[str | None]] = {}
    con = duckdb.connect(str(settings.analytics_path(cid)), read_only=True)
    try:
        for tab_name, table in tables.items():
            rows = con.execute(
                f'SELECT CAST("date" AS DATE) FROM "{table}" ORDER BY CAST("units" AS INTEGER)'
            ).fetchall()
            out[tab_name] = [d.isoformat() if d is not None else None for (d,) in rows]
    finally:
        con.close()
    return out


@pytest.mark.parametrize(
    ("timezone", "now", "dates", "want"),
    [
        pytest.param(
            "Asia/Kolkata",
            dt.datetime(2026, 12, 25, 19, 0, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2026-12-24", "2026-12-25", "2026-12-26"],
            id="ist-0030",
        ),
        pytest.param(
            "Asia/Kolkata",
            dt.datetime(2026, 12, 25, 23, 59, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2026-12-24", "2026-12-25", "2026-12-26"],
            id="ist-0529",
        ),
        pytest.param(
            "Asia/Kolkata",
            dt.datetime(2026, 12, 26, 0, 0, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2026-12-24", "2026-12-25", "2026-12-26"],
            id="ist-0530",
        ),
        pytest.param(
            "UTC",
            dt.datetime(2026, 12, 25, 19, 0, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2025-12-24", "2025-12-25", "2025-12-26"],
            id="utc",
        ),
        pytest.param(
            "America/Los_Angeles",
            dt.datetime(2026, 12, 26, 5, 0, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2025-12-24", "2025-12-25", "2025-12-26"],
            id="los-angeles-2100",
        ),
        pytest.param(
            "Asia/Kolkata",
            dt.datetime(2026, 12, 31, 19, 0, tzinfo=dt.UTC),
            ["30 Dec", "31 Dec", "1 Jan"],
            ["2026-12-30", "2026-12-31", "2027-01-01"],
            id="ist-new-year",
        ),
        pytest.param(
            "",
            dt.datetime(2026, 12, 25, 19, 0, tzinfo=dt.UTC),
            ["24 Dec", "25 Dec", "26 Dec"],
            ["2026-12-24", "2026-12-25", "2026-12-26"],
            id="empty-tz-fallback",
        ),
        pytest.param(
            "Asia/Kolkata",
            dt.datetime(2028, 2, 28, 19, 0, tzinfo=dt.UTC),
            ["27 Feb", "28 Feb", "29 Feb"],
            ["2028-02-27", "2028-02-28", "2028-02-29"],
            id="ist-leap-day",
        ),
    ],
)
def test_read_tabs_uses_company_local_date(
    session_factory, two_companies, tmp_path, db_url, timezone, now, dates, want
):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    sheet = _sheet("Orders", [["Date", "Units"], *([d, str(i)] for i, d in enumerate(dates))])
    got = _read_dates(session_factory, cid, tmp_path, timezone=timezone, now=now, sheets=[sheet])
    assert got["Orders"] == want


def test_read_tabs_preserves_explicit_years_title_fy_and_row_year(
    session_factory, two_companies, tmp_path, db_url
):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    now = dt.datetime(2026, 12, 25, 19, 0, tzinfo=dt.UTC)
    explicit = _sheet(
        "Explicit",
        [["Date", "Units"], ["24 Dec 2025", "1"], ["25 Dec 2025", "2"], ["26 Dec 2025", "3"]],
    )
    fy_tab = _sheet(
        "FY",
        [["Date", "Units"], ["15 Nov", "1"], ["20 Dec", "2"], ["10 Jan", "3"]],
        title_row="Sales FY27",
    )
    row_year = _sheet(
        "WithMonth",
        [
            ["Month", "Date", "Units"],
            ["Dec 2025", "24 Dec", "1"],
            ["Mar 2026", "15 Mar", "2"],
        ],
    )
    got = _read_dates(
        session_factory,
        cid,
        tmp_path,
        timezone="Asia/Kolkata",
        now=now,
        sheets=[explicit, fy_tab, row_year],
    )
    assert got["Explicit"] == ["2025-12-24", "2025-12-25", "2025-12-26"]
    assert got["FY"] == ["2026-11-15", "2026-12-20", "2027-01-10"]
    assert got["WithMonth"] == ["2025-12-24", "2026-03-15"]


def test_read_tabs_keeps_one_local_date_across_tabs_and_midnight(
    session_factory, two_companies, tmp_path, db_url
):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    rows = [["Date", "Units"], ["24 Dec", "1"], ["25 Dec", "2"], ["26 Dec", "3"]]
    sheets = [_sheet("Tab A", rows), _sheet("Tab B", rows)]
    # First call (read start) is 23:59 IST on 25 Dec; every later call is 05:31 IST on 26 Dec
    # (past both local and UTC midnight). Both tabs must keep the single read-start local date
    # (25 Dec 2026), not switch mid-read when clock() advances.
    clock_ticks = [
        dt.datetime(2026, 12, 25, 18, 29, tzinfo=dt.UTC),
        dt.datetime(2026, 12, 26, 0, 1, tzinfo=dt.UTC),
    ]
    got = _read_dates(
        session_factory,
        cid,
        tmp_path,
        timezone="Asia/Kolkata",
        now=clock_ticks,
        sheets=sheets,
    )
    assert got["Tab A"] == got["Tab B"] == ["2025-12-24", "2025-12-25", "2025-12-26"]


def test_read_tabs_is_deterministic_across_repeated_reads(
    session_factory, two_companies, tmp_path, db_url
):
    if not db_url.startswith("sqlite"):
        pytest.skip("one metadata DB is enough here")
    cid, _ = two_companies
    now = dt.datetime(2026, 12, 25, 19, 0, tzinfo=dt.UTC)
    sheet = _sheet("Orders", [["Date", "Units"], ["24 Dec", "1"], ["25 Dec", "2"], ["26 Dec", "3"]])
    first = _read_dates(
        session_factory, cid, tmp_path / "r1", timezone="Asia/Kolkata", now=now, sheets=[sheet]
    )
    second = _read_dates(
        session_factory, cid, tmp_path / "r2", timezone="Asia/Kolkata", now=now, sheets=[sheet]
    )
    assert first == second == {"Orders": ["2026-12-24", "2026-12-25", "2026-12-26"]}
