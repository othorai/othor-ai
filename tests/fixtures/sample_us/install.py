# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak set up in a running app, as its owner would leave it after onboarding: the
company (USD, January–December, America/Chicago), its owner, the ERP and the warehouse
connected read-only, the Weekly Flash, the hand-built Business Model confirmed, setup done,
nightly runs paused (the caller runs the nights it wants). Dev, demo and the sample sign-up only.

    install_us(ctx, *, as_of=GOLDEN, config=None, slug=SLUG, email=OWNER_EMAIL) -> Installed

`config`: source name (`sunnyoak_erp`, `sunnyoak_dw`) → connection settings, where the databases
loaded with `generate(as_of=…)` live (default: the dev compose hosts, databases `sunnyoak_erp` and
`sunnyoak_dw`). `slug` and `email` let the sign-up install one copy per visitor.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import sqlalchemy as sa

from othor.connectors import credentials
from othor.connectors.models import Source
from othor.core.events import record_event
from othor.core.models import AppUser, Company, Membership, SetupState
from othor.core.tenancy import system_scope, tenant_scope
from othor.engine.context import EngineContext
from othor.ontology import service
from tests.fixtures.sample_company.app_demo import PASSWORD, Installed, start_watches
from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.catalog import catalog_from_generator
from tests.fixtures.sample_us.generate import DW, ERP, generate
from tests.fixtures.sample_us.ontology import sample_ontology
from tests.fixtures.sample_us.ontology import watches as us_watches

SLUG = co.SLUG
OWNER_EMAIL = co.OWNER["email"]
# the dev compose hosts (docker-compose.yml), each with its own Sunny Oak database
CONFIG: dict[str, dict[str, Any]] = {
    ERP: {"host": "erp-db", "port": 3306, "database": ERP, "user": "othor_ro"},
    DW: {
        "host": "sales-dw",
        "port": 5432,
        "database": DW,
        "user": "othor_ro",
        "schemas": ["dw", "public"],
    },
}


def install_us(
    ctx: EngineContext,
    *,
    as_of: dt.date = co.GOLDEN,
    config: dict[str, dict[str, Any]] | None = None,
    slug: str = SLUG,
    email: str = OWNER_EMAIL,
    password: str = PASSWORD,
) -> Installed:
    """Idempotent: an existing company with this slug is left as it is (created=False)."""
    config = config or CONFIG
    with ctx.sf() as s, system_scope("demo: install the US sample company"):
        found = s.scalars(sa.select(Company).where(Company.slug == slug)).first()
        user = s.scalars(sa.select(AppUser).where(AppUser.email == email)).first()
        if found is not None:
            return Installed(found.id, created=False, user_id=user.id if user else None,
                             currency=found.currency)  # fmt: skip
        if user is None:
            user = AppUser(email=email, name=co.OWNER["name"])
            s.add(user)
        company = Company(
            slug=slug,
            name=co.NAME,
            website=f"https://{co.WEBSITE}",
            fiscal_year_start_month=co.FISCAL_YEAR_START_MONTH,
            currency=co.CURRENCY,
            timezone=co.TIMEZONE,
            paused=True,
        )
        s.add(company)
        s.flush()
        company.workspace_id = company.id
        cid, uid = company.id, user.id
        s.commit()

    sample = generate(as_of=as_of)
    with ctx.sf() as s, tenant_scope(cid):
        s.add(Membership(company_id=cid, user_id=uid, role="owner"))
        ids = catalog_from_generator(s, sample, erp_schema=config[ERP]["database"])
        for name, sid in ids.items():
            if name not in config:  # the Weekly Flash: the Sheets stand-in, no password
                continue
            src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
            src.config = {"ssl": "disable", **config[name]}
            credentials.store(s, ctx.key, cid, sid, {"password": password})
        service.apply(s, retarget(sample_ontology(), config[ERP]["database"]), actor=str(uid),
                      reason="Sample Business Model")  # fmt: skip
        service.confirm(s, actor=str(uid))
        start_watches(s, us_watches(), since=as_of, actor=str(uid))
        s.add(SetupState(company_id=cid, current_step="done", step_data={}))
        record_event(
            s,
            actor="demo",
            action="demo.installed",
            object_type="company",
            object_id=cid,
            after={"slug": slug, "sources": sorted(ids), "as_of": as_of.isoformat(),
                   "currency": co.CURRENCY, "paused": True, "sample": "us"},
        )  # fmt: skip
        s.commit()
    return Installed(cid, created=True, user_id=uid, currency=co.CURRENCY)


def retarget(changes: list, database: str) -> list:
    """The Business Model read from another MySQL database: in MySQL a database is the schema."""
    if database == ERP:
        return changes
    from tests.fixtures.sample_us.e2e import retarget as _retarget

    return _retarget(changes, database)
