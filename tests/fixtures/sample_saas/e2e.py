# SPDX-License-Identifier: Apache-2.0
"""Lamp Software's real-path nights: the sources loaded as of each night into their own
databases (`bikeapp_app_e2e` in the sample MySQL, `bikeapp_dw_e2e` in the sample Postgres), so
neither Indigo's nor Sunny Oak's databases are touched. As Sunny Oak's `e2e.py`."""

from __future__ import annotations

import copy
import os
from typing import Any

import sqlalchemy as sa

from othor.ontology.service import Change
from tests.fixtures.sample_company.load import load_mysql, load_postgres
from tests.fixtures.sample_saas.catalog import DW_SCHEMAS
from tests.fixtures.sample_saas.generate import APP, SaasCompany

_W = f"_{w}" if (w := os.environ.get("PYTEST_XDIST_WORKER")) else ""
APP_DB = "bikeapp_app_e2e" + _W
DW_DB = "bikeapp_dw_e2e" + _W
RO = "othor_ro"


def config(name: str) -> dict[str, Any]:
    base = {"host": "localhost", "user": RO, "ssl": "disable"}
    if name == APP:
        return {**base, "port": 3307, "database": APP_DB}
    return {**base, "port": 5443, "database": DW_DB, "schemas": DW_SCHEMAS}


def _url(admin: str, database: str) -> str:
    return sa.make_url(admin).set(database=database).render_as_string(hide_password=False)


def ensure_databases(app_admin: str, dw_admin: str) -> tuple[str, str]:
    """Create the two databases (once) with the read-only grants a customer would give."""
    eng = sa.create_engine(app_admin)
    with eng.begin() as c:
        c.execute(sa.text(f"CREATE DATABASE IF NOT EXISTS `{APP_DB}`"))
        c.execute(sa.text(f"GRANT SELECT, SHOW VIEW ON `{APP_DB}`.* TO '{RO}'@'%'"))
    eng.dispose()
    eng = sa.create_engine(dw_admin, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        if not c.execute(
            sa.text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": DW_DB}
        ).first():
            c.execute(sa.text(f'CREATE DATABASE "{DW_DB}"'))
        c.execute(sa.text(f'GRANT CONNECT ON DATABASE "{DW_DB}" TO {RO}'))
    eng.dispose()
    return _url(app_admin, APP_DB), _url(dw_admin, DW_DB)


def load_night(c: SaasCompany, app_url: str, dw_url: str) -> None:
    load_mysql(app_url, c.app)
    load_postgres(dw_url, c.dw)


def retarget(changes: list[Change], database: str = APP_DB) -> list[Change]:
    """Billing-and-CRM table references → another MySQL database (the source keeps its name)."""

    def walk(v: Any) -> Any:
        if isinstance(v, dict):
            out = {k: walk(x) for k, x in v.items()}
            if out.get("source") == APP and out.get("schema") == APP:
                out["schema"] = database
            return out
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    return [
        Change(ch.op, ch.type, ch.key, walk(copy.deepcopy(ch.body)), ch.source_ref)
        for ch in changes
    ]
