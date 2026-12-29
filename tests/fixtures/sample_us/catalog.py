# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's scanned catalog, built from the generator's frames the way an M2 scan would
(names, types, uses and personal columns by the M2 rules), as Indigo's `catalog.py` does."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy.orm import Session

from othor.connectors.classify import stable_key
from othor.connectors.models import Source, SourceColumn, SourceTable
from othor.connectors.sheets.detect import detect, tab_use
from tests.fixtures.sample_company.catalog import _table
from tests.fixtures.sample_us.generate import DW, ERP, UsCompany


def _source(s: Session, kind: str, name: str, config: dict[str, Any]) -> Source:
    src = Source(kind=kind, name=name, status="connected", config=config, in_setup=True)
    s.add(src)
    s.flush()
    return src


def catalog_from_generator(
    s: Session,
    company: UsCompany,
    *,
    with_flash: bool = True,
    erp_schema: str = ERP,
    today: dt.date | None = None,
) -> dict[str, uuid.UUID]:
    """Inside a tenant scope. Returns source name → id. `erp_schema`: the MySQL database the
    ERP source reads (`sunnyoak_erp_e2e` for the e2e nights)."""
    out = {}
    erp = _source(s, "mysql", ERP, {"database": erp_schema})
    for name, df in sorted(company.erp.items()):
        _table(s, erp, erp_schema, name, df, stable_key(erp_schema, name))
    out[ERP] = erp.id
    dw = _source(s, "postgres", DW, {"database": DW, "schemas": ["dw", "public"]})
    for schema, tables in sorted(company.dw.items()):
        for name, df in sorted(tables.items()):
            _table(s, dw, schema, name, df, stable_key(schema, name))
    out[DW] = dw.id
    if not with_flash:
        s.flush()
        return out
    today = today or company.as_of
    for doc in company.sheets.values():
        title = doc["properties"]["title"]
        gs = _source(s, "gsheets", title, {"files": [{"id": doc["spreadsheetId"], "title": title}]})
        for sheet in doc["sheets"]:
            shape = detect(sheet, today=today)
            use = tab_use(shape)
            name = sheet["properties"]["title"]
            t = SourceTable(
                source_id=gs.id,
                schema=title,
                name=name,
                kind="tab",
                state="done",
                row_count=shape.row_count,
                use=use.use,
                use_reason=use.reason,
                scan_use=use.use,
                stable_key=stable_key(doc["spreadsheetId"], name),
            )
            s.add(t)
            s.flush()
            personal = dict(use.personal)
            for i, c in enumerate(shape.data_columns):
                kind = {"date": "date", "number": "decimal"}.get(c.kind, "text")
                s.add(
                    SourceColumn(
                        table_id=t.id,
                        position=i,
                        name=c.header,
                        data_type=c.kind,
                        kind=kind,
                        is_personal=c.header in personal,
                        personal_kind=personal.get(c.header),
                    )
                )
        out[title] = gs.id
    s.flush()
    return out
