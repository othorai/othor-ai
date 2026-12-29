# SPDX-License-Identifier: Apache-2.0
"""Lamp Software's scanned catalog, built from the generator's frames the way a scan would
(names, types, uses and personal columns by the scan's rules), as Sunny Oak's `catalog.py` does."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from othor.connectors.classify import stable_key
from othor.connectors.models import Source
from tests.fixtures.sample_company.catalog import _table
from tests.fixtures.sample_saas.generate import APP, DW, SaasCompany

DW_SCHEMAS = ["finance", "product", "support"]


def _source(s: Session, kind: str, name: str, config: dict[str, Any]) -> Source:
    src = Source(kind=kind, name=name, status="connected", config=config, in_setup=True)
    s.add(src)
    s.flush()
    return src


def catalog_from_generator(
    s: Session, company: SaasCompany, *, app_schema: str = APP
) -> dict[str, uuid.UUID]:
    """Inside a tenant scope. Returns source name → id. `app_schema`: the MySQL database the
    billing-and-CRM source reads (`bikeapp_app_e2e` for the e2e nights)."""
    out = {}
    app = _source(s, "mysql", APP, {"database": app_schema})
    for name, df in sorted(company.app.items()):
        _table(s, app, app_schema, name, df, stable_key(app_schema, name))
    out[APP] = app.id
    dw = _source(s, "postgres", DW, {"database": DW, "schemas": DW_SCHEMAS})
    for schema, tables in sorted(company.dw.items()):
        for name, df in sorted(tables.items()):
            _table(s, dw, schema, name, df, stable_key(schema, name))
    out[DW] = dw.id
    s.flush()
    return out
