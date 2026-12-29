# SPDX-License-Identifier: Apache-2.0
"""`make demo`: the Indigo Thread sample company set up in a running app, as an owner would leave it
after onboarding: the company, its owner, the two sample databases connected read-only, the hand-built
Business Model confirmed (with the Surat shutdown answered), setup done, nightly runs paused (#212:
the sample's data ends 4 Nov, so a night the worker queued for today would become the newest brief).
`othor demo` then runs one night, 1 Nov, and prints its brief's link. Runs inside the app container (it holds the instance key and the data folder), after
`make dev && make seed`. Dev and demo only: not in the image, like `othor seed`.
"""

from __future__ import annotations

import datetime as dt
import os
import uuid
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa

from othor.connectors import credentials
from othor.connectors.models import Source
from othor.core.events import record_event
from othor.core.models import AppUser, Company, Event, Membership, SetupState
from othor.core.tenancy import system_scope, tenant_scope
from othor.engine.context import EngineContext
from othor.engine.models import Run
from othor.ontology import service
from tests.fixtures.sample_company import generate
from tests.fixtures.sample_company.catalog import catalog_from_generator
from tests.fixtures.sample_company.ontology import sample_ontology, surat_answer
from tests.fixtures.sample_company.ontology import watches as sample_watches

SLUG = "indigothread"
NAME = "Indigo Thread Co."
EMAIL = "owner@indigothread.example"
OWNER_NAME = "Uday Kamath"

# the sample databases as the app and worker containers reach them (docker-compose.yml)
CONFIG: dict[str, dict[str, Any]] = {
    "erp_db": {"host": "erp-db", "port": 3306, "database": "erp_db", "user": "othor_ro"},
    "sales_dw": {
        "host": "sales-dw",
        "port": 5432,
        "database": "sales_dw",
        "user": "othor_ro",
        "schemas": ["public", "sales_dw"],
    },
}
# outside Docker those names mean nothing (#259): the URLs `othor seed` reads say where they are
URL_VARS = {"erp-db": "OTHOR_SAMPLE_MYSQL_URL", "sales-dw": "OTHOR_SAMPLE_PG_URL"}
PASSWORD = "othor_ro_dev"  # the read-only login `make seed` creates in both sample databases

# the public demo in US dollars by default, rupees on request (owner, 25 Nov 2026); the time zone
# follows, as in the README's pictures. Number grouping follows the currency (othor/core/fmt.py).
TIMEZONE = {"USD": "America/New_York", "INR": "Asia/Kolkata"}
AS_OF = dt.date(2026, 11, 4)  # the sample's last day of data (`make seed`)


@dataclass(frozen=True)
class Installed:
    company_id: uuid.UUID
    created: bool
    user_id: uuid.UUID | None = None  # the owner, for the one-time sign-in link
    currency: str = "USD"


def at_sample_hosts(config: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """`config` with each compose host and port replaced by its URL variable's, where set; without
    them, as in Docker, unchanged. Only the host and port: the URLs carry the admin login that
    seeds the databases, and a source is read through the read-only one. Every sample company's
    installer reads its hosts here."""
    return {name: {**c, **_address(URL_VARS[c["host"]])} for name, c in config.items()}


def _address(var: str) -> dict[str, Any]:
    raw = os.environ.get(var, "").strip()
    if not raw:
        return {}
    try:
        url = sa.make_url(raw)
    except (sa.exc.ArgumentError, ValueError):
        # never the value: it holds a password
        raise ValueError(f"{var} isn't a database URL (.env.example shows one)") from None
    return {k: v for k, v in (("host", url.host), ("port", url.port)) if v}


def install(ctx: EngineContext, *, as_of: dt.date = AS_OF, currency: str = "USD") -> Installed:
    """Idempotent: an existing indigothread is left as it is (created=False), its currency too."""
    if currency not in TIMEZONE:
        raise ValueError(f"currency is one of {', '.join(sorted(TIMEZONE))}")
    config = at_sample_hosts(CONFIG)  # before anything is saved: it refuses a bad URL
    with ctx.sf() as s, system_scope("demo: install the sample company"):
        found = s.scalars(sa.select(Company).where(Company.slug == SLUG)).first()
        user = s.scalars(sa.select(AppUser).where(AppUser.email == EMAIL)).first()
        if found is not None:
            return Installed(
                found.id, created=False, user_id=user.id if user else None, currency=found.currency
            )
        if user is None:
            user = AppUser(email=EMAIL, name=OWNER_NAME)
            s.add(user)
        company = Company(
            slug=SLUG,
            name=NAME,
            website="https://indigothread.example",
            fiscal_year_start_month=4,
            currency=currency,
            timezone=TIMEZONE[currency],
            paused=True,  # #212: no night of the worker's own; `othor demo` runs 1 Nov
        )
        s.add(company)
        s.flush()
        company.workspace_id = company.id
        cid, uid = company.id, user.id
        s.commit()

    sample = generate.generate(as_of=as_of)  # the same data `make seed` loaded
    with ctx.sf() as s, tenant_scope(cid):
        s.add(Membership(company_id=cid, user_id=uid, role="owner"))
        ids = catalog_from_generator(s, sample)
        for name, sid in ids.items():
            src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
            src.config = {**config[name], "ssl": "disable"}
            credentials.store(s, ctx.key, cid, sid, {"password": PASSWORD})
        service.apply(s, sample_ontology(), actor=str(uid), reason="Sample Business Model")
        service.confirm(s, actor=str(uid))
        # the owner's Home answer of 28 Oct: the Surat shutdown is the same dates every year
        service.apply(s, surat_answer(), actor=str(uid), reason="Answered on Home")
        start_watches(s, sample_watches(), since=as_of, actor=str(uid))
        s.add(SetupState(company_id=cid, current_step="done", step_data={}))
        record_event(
            s,
            actor="demo",
            action="demo.installed",
            object_type="company",
            object_id=cid,
            after={
                "slug": SLUG,
                "sources": sorted(ids),
                "as_of": as_of.isoformat(),
                "currency": currency,
                "paused": True,
            },
        )
        s.commit()
    return Installed(cid, created=True, user_id=uid, currency=currency)


def start_watches(s: Any, specs: list[dict[str, Any]], *, since: dt.date, actor: str) -> None:
    """The sample's watches (Business Model level 3), started as the owner starts one."""
    from othor.engine import watches

    for w in specs:
        watches.create(s, **w, since=since, actor=actor)


def hold(ctx: EngineContext, company_id: uuid.UUID) -> bool:
    """Pause the demo company's nightly runs (#212), for a demo installed before they were paused
    at install. True when it changed it."""
    with ctx.sf() as s, tenant_scope(company_id):
        c = s.scalars(sa.select(Company).where(Company.id == company_id)).one()
        if c.paused:
            return False
        c.paused = True
        record_event(
            s,
            actor="demo",
            action="demo.paused",
            object_type="company",
            object_id=company_id,
            before={"paused": False},
            after={"paused": True},
        )
        s.commit()
    return True


def unread(ctx: EngineContext, company_id: uuid.UUID, night: dt.date) -> list[str]:
    """The sources the night's last run couldn't read, each as "erp_db at erp-db:3306: <why>".
    Such a night still makes a brief, an empty one that reads as a quiet day (#259)."""
    with ctx.sf() as s, tenant_scope(company_id):
        run = s.scalars(
            sa.select(Run).where(Run.run_date == night).order_by(Run.number.desc()).limit(1)
        ).first()
        stale = (run.summary or {}).get("stale_sources") if run is not None else None
        if run is None or not stale:
            return []
        q = sa.select(Event).where(Event.action == "source.stale", Event.object_id == str(run.id))
        reasons = {e.after["source"]: e.after["reason"] for e in s.scalars(q) if e.after}
        config = {x.name: x.config for x in s.scalars(sa.select(Source))}
    out = []
    for name in stale:
        c = config.get(name) or {}
        at = f" at {c['host']}:{c.get('port')}" if c.get("host") else ""  # an upload has no host
        out.append(f"{name}{at}: {reasons.get(name) or 'no reason recorded'}")
    return out


def brief_path(ctx: EngineContext, company_id: uuid.UUID, date: str) -> str:
    """The night's issue of the default brief (else the first one): `/brief/<id>?date=<date>`;
    `/brief` before any brief exists."""
    from othor.briefs.models import Brief

    with ctx.sf() as s, tenant_scope(company_id):
        b = s.scalars(
            sa.select(Brief)
            .where(Brief.status == "active", Brief.deleted_at.is_(None))
            .order_by(Brief.is_default.desc(), Brief.position, Brief.id)
        ).first()
    return f"/brief/{b.id}?date={date}" if b is not None else "/brief"
