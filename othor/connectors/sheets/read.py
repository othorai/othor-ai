# SPDX-License-Identifier: Apache-2.0
"""Read a Google Sheets source's confirmed tabs whole, with their confirmed shape, into the
company's DuckDB store (docs/05 "Sync"). Used by the nightly run and, through it, by Read now.

A renamed or moved column marks the tab `needs_check` before any number breaks; a revoked token
disconnects the source. No row values are logged.

Each read takes a tab down to its last filled row, so rows added since the scan are read (#202:
the scan's last row was kept and every row after it went unread); only a last row the owner chose
stays fixed. Column kinds stay as confirmed; a cell that doesn't fit is read as empty and
counted, and a tab skipped, failed or partly read is said on the source's health in plain words.
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.connectors import credentials
from othor.connectors.models import SheetTab, Source, SourceColumn
from othor.connectors.service import mark_disconnected
from othor.connectors.sheets.access import client_for
from othor.connectors.sheets.client import AccessRemoved, TokenRevoked
from othor.connectors.sheets.detect import detect
from othor.connectors.sheets.extract import extract_counted, header_fingerprint, load_duckdb
from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.events import SYSTEM_ACTOR, record_event
from othor.core.localtime import local_date
from othor.core.models import Company, Event
from othor.core.numbers import N

log = logging.getLogger(__name__)
FIXED = "last_row_fixed"  # on tab.shape: the last row the owner chose (10c), or None


def duckdb_table(tab: SheetTab) -> str:
    return f"sheet_{tab.table_id.hex[:12]}" if tab.table_id else f"sheet_{tab.id.hex[:12]}"


@dataclass
class SheetsRead:
    ok: bool
    rows: int = 0
    tabs: int = 0
    reason: str | None = None  # why the source couldn't be read (no row values)
    skipped: list[str] = field(default_factory=list)  # tab names: needs_check / access_removed
    problems: list[str] = field(default_factory=list)  # plain sentences: tabs skipped, partly read


def fixed_last_row(s: Session, tab: SheetTab) -> int | None:
    """The last row the owner chose for the tab (10c last-row selector), else None: the tab is
    then read to its last filled row. `tab.last_row` alone can't say which, as each scan stores
    the row it found there; a tab from before #202 looks for the owner's choice in its events
    and keeps the answer on its shape."""
    got = (tab.shape or {}).get(FIXED, ...)
    if got is not ...:
        return got if isinstance(got, int) else None
    fixed: int | None = None
    for after in s.scalars(
        sa.select(Event.after)
        .where(
            Event.object_type == "sheet_tab",
            Event.object_id == str(tab.id),
            Event.action == "sheet_tab.shape_changed",
        )
        .order_by(Event.at)
    ):
        lr = (after or {}).get("last_row")
        if isinstance(lr, int):
            fixed = lr
    tab.shape = {**(tab.shape or {}), FIXED: fixed}
    return fixed


def confirmed_kinds(tab: SheetTab) -> dict[str, str]:
    """header → date · number · text, as the tab's columns were confirmed (its shape)."""
    if tab.status != "confirmed":
        return {}
    return {
        str(c["header"]): str(c["kind"])
        for c in (tab.shape or {}).get("columns", [])
        if c.get("header") and c.get("kind") in ("date", "number", "text")
    }


def unread_line(tab: str, header: str, kind: str, n: int) -> str:
    """Plain words for cells read as empty: never a value."""
    cells = "1 cell" if n == 1 else f"{N.count(n)} cells"
    verb = "isn’t" if n == 1 else "aren’t"
    if kind == "date":
        return f"{cells} in {header} on the {tab} tab {verb} a date, so those rows have no date."
    return f"{cells} in {header} on the {tab} tab {verb} a number, so they count as empty."


def read_tabs(
    settings: Settings,
    sf: sessionmaker[Session],
    key: InstanceKey,
    source_id: uuid.UUID,
    clock: Callable[[], dt.datetime],
) -> SheetsRead:
    """Inside the caller's tenant scope."""
    with sf() as s:
        src = s.scalars(sa.select(Source).where(Source.id == source_id)).one()
        secret = credentials.load(s, key, src.company_id, src.id)
        company = s.scalars(sa.select(Company).where(Company.id == src.company_id)).one()
        fy_start = int(company.fiscal_year_start_month or 4)
        tabs = s.scalars(
            sa.select(SheetTab).where(
                SheetTab.source_id == source_id,
                SheetTab.selected.is_(True),
                SheetTab.status == "confirmed",
            )
        ).all()
        for x in (src, company, *tabs):
            s.expunge(x)
    t0 = clock()
    today = local_date(company, t0)
    try:
        client, new_secret = client_for(settings, secret)
        client.account()
    except TokenRevoked as exc:
        with sf() as s:
            mark_disconnected(s, source_id, str(exc), now=clock())
            s.commit()
        return SheetsRead(ok=False, reason=str(exc)[:300])
    if new_secret:
        with sf() as s:
            credentials.store(s, key, src.company_id, src.id, new_secret)
            s.commit()
    out = SheetsRead(ok=True)
    docs: dict[str, dict[str, Any]] = {}
    path = settings.analytics_path(src.company_id)
    for tab in sorted(tabs, key=lambda t: (t.spreadsheet_id, t.tab_name)):
        with sf() as s:
            row = s.scalars(sa.select(SheetTab).where(SheetTab.id == tab.id)).one()
            try:
                doc = docs.get(tab.spreadsheet_id) or client.get(tab.spreadsheet_id)
            except AccessRemoved:
                row.status = "access_removed"
                out.skipped.append(tab.tab_name)
                out.problems.append(
                    f"The {tab.tab_name} tab’s spreadsheet isn’t shared with Othor AI any more, "
                    "so it wasn’t read."
                )
                s.commit()
                continue
            docs[tab.spreadsheet_id] = doc
            sheet = next(
                (x for x in doc["sheets"] if x["properties"]["title"] == tab.tab_name), None
            )
            if sheet is None:
                row.status = "needs_check"
                out.skipped.append(tab.tab_name)
                out.problems.append(f"The {tab.tab_name} tab is gone, so it wasn’t read.")
                s.commit()
                continue
            shape = detect(
                sheet,
                today=today,
                header_row=tab.header_row,
                last_row=fixed_last_row(s, row),
                units=tab.units,
                kinds=confirmed_kinds(row),
            )
            if header_fingerprint(shape) != tab.header_fingerprint:
                row.status = "needs_check"
                out.skipped.append(tab.tab_name)
                out.problems.append(
                    f"A column on the {tab.tab_name} tab was renamed, added or moved, "
                    "so the tab wasn’t read. Check it on the source."
                )
                record_event(
                    s,
                    actor=SYSTEM_ACTOR,
                    action="sheet_tab.needs_check",
                    object_type="sheet_tab",
                    object_id=tab.id,
                    before={"fingerprint": tab.header_fingerprint},
                    after={"fingerprint": header_fingerprint(shape)},
                )
                s.commit()
                continue
            # the tab came whole; its personal columns are left out here, before the store (rule 3)
            personal = set(
                s.scalars(
                    sa.select(SourceColumn.name).where(
                        SourceColumn.table_id == tab.table_id, SourceColumn.is_personal.is_(True)
                    )
                ).all()
            )
            # the scan stores a column's name to 200 characters
            personal |= {c.header for c in shape.columns if c.header[:200] in personal}
            try:
                df, unread = extract_counted(
                    sheet, shape, skip=personal, today=today, fy_start_month=fy_start
                )
                n = load_duckdb(path, duckdb_table(tab), df)
            except Exception as e:  # one tab's failure keeps its last good copy, not the night
                log.warning("sheet tab not read: %s", type(e).__name__)
                out.skipped.append(tab.tab_name)
                out.problems.append(
                    f"The {tab.tab_name} tab couldn’t be read, so its last good copy is used."
                )
                s.commit()
                continue
            kinds = {c.header: c.kind for c in shape.columns}
            out.problems += [
                unread_line(tab.tab_name, h, kinds.get(h, ""), k) for h, k in sorted(unread.items())
            ]
            row.last_row = shape.last_row
            out.rows += n
            out.tabs += 1
            s.commit()
    record_read(
        sf,
        source_id,
        clock,
        rows=out.rows,
        tabs=out.tabs,
        ms=_ms(t0, clock()),
        problems=out.problems,
    )
    return out


def record_read(
    sf: sessionmaker[Session],
    source_id: uuid.UUID,
    clock: Callable[[], dt.datetime],
    *,
    rows: int,
    ms: int,
    tabs: int | None = None,
    tables: int | None = None,
    run_id: uuid.UUID | None = None,
    problems: list[str] | None = None,
) -> None:
    """The source's last read: shown on the Sources page and the source panel. `problems`
    (plain sentences): what the read left out; none clears an earlier night's."""
    with sf() as s:
        src = s.scalars(sa.select(Source).where(Source.id == source_id)).one()
        src.last_read_at = clock()
        last: dict[str, Any] = {"rows": rows, "ms": ms, "at": clock().isoformat()}
        if tabs is not None:
            last["tabs"] = tabs
        if tables is not None:
            last["tables"] = tables
        if run_id is not None:
            last["run_id"] = str(run_id)
        health = {**(src.health or {}), "last_read": last}
        health.pop("problem", None)
        if problems:
            health["problem"] = {"kind": "partial", "lines": problems[:20], "at": last["at"]}
        src.health = health
        after: dict[str, Any] = {"rows": rows}
        if tabs is not None:
            after["tabs"] = tabs
        if tables is not None:
            after["tables"] = tables
        if problems:
            after["problems"] = problems[:20]
        record_event(
            s,
            actor=SYSTEM_ACTOR,
            action="source.read",
            object_type="source",
            object_id=source_id,
            after=after,
        )
        s.commit()


def mark_problem(
    sf: sessionmaker[Session], source_id: uuid.UUID, clock: Callable[[], dt.datetime], line: str
) -> None:
    """The night couldn't read the source or work out its numbers: said on its health in plain
    words until a later read goes through."""
    with sf() as s:
        src = s.scalars(sa.select(Source).where(Source.id == source_id)).first()
        if src is None:
            return
        before = (src.health or {}).get("problem")
        problem = {"kind": "failed", "lines": [line], "at": clock().isoformat()}
        src.health = {**(src.health or {}), "problem": problem}
        record_event(
            s,
            actor=SYSTEM_ACTOR,
            action="source.problem",
            object_type="source",
            object_id=source_id,
            before={"problem": before} if before else None,
            after={"problem": problem},
        )
        s.commit()


def _ms(a: dt.datetime, b: dt.datetime) -> int:
    return int((b - a).total_seconds() * 1000)
