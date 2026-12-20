# SPDX-License-Identifier: Apache-2.0
"""Run Sunny Oak's nights the real way (read, materialise, probes, derive, detect, seal),
on its own SQLite metadata and its own e2e databases. Used by `tests/e2e/test_us_nights.py` and
by the quality check (`python -m tests.fixtures.sample_us.nights <out> <first> <last>`).
Needs the sample MySQL and Postgres (`make dev`)."""

from __future__ import annotations

import datetime as dt
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from othor.connectors import credentials
from othor.connectors.models import Source
from othor.core.models import Company
from othor.core.tenancy import system_scope, tenant_scope
from othor.engine import orchestrator
from othor.engine.context import EngineContext
from othor.engine.store import RunFiles, read_json
from othor.ontology import service
from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us import e2e
from tests.fixtures.sample_us.catalog import catalog_from_generator
from tests.fixtures.sample_us.generate import generate
from tests.fixtures.sample_us.ontology import sample_ontology

OWNER = "00000000-0000-0000-0000-0000000000a1"


def clock(night: dt.date):
    """2:05 AM in Cedar Rapids on the night's date (08:05 UTC in winter)."""
    at = dt.datetime.combine(night, dt.time(8, 5), tzinfo=dt.UTC)
    return lambda: at


@dataclass
class Nights:
    ctx: EngineContext
    company_id: uuid.UUID
    runs: dict[dt.date, uuid.UUID] = field(default_factory=dict)

    def out(self, night: dt.date, name: str) -> Any:
        return read_json(
            RunFiles(self.ctx.settings.runs_dir(self.company_id), self.runs[night]).outputs / name
        )


def engine_ctx(sf, tmp: Path, night: dt.date) -> EngineContext:
    from tests.integration.run_world import engine_ctx as _ctx

    return _ctx(sf, tmp, clock=clock(night))


def setup(tmp: Path, erp_admin: str, dw_admin: str, first: dt.date, *, with_flash: bool = False):
    """Metadata, the company, its sources and its Business Model as of `first`."""
    from othor.core.db import make_engine, make_session_factory
    from othor.migrations.runner import upgrade

    url = f"sqlite:///{tmp / 'meta.db'}"
    upgrade(url)
    sf = make_session_factory(make_engine(url))
    with sf() as s, system_scope("e2e"):
        c = Company(
            slug=co.SLUG,
            name=co.NAME,
            currency=co.CURRENCY,
            timezone=co.TIMEZONE,
            fiscal_year_start_month=co.FISCAL_YEAR_START_MONTH,
        )
        s.add(c)
        s.commit()
        cid = c.id
    erp_url, dw_url = e2e.ensure_databases(erp_admin, dw_admin)
    ctx = engine_ctx(sf, tmp, first)
    sample = generate(as_of=first)
    e2e.load_night(sample, erp_url, dw_url, ctx.settings.sample_dir / "sheets")
    with ctx.sf() as s, tenant_scope(cid):
        ids = catalog_from_generator(s, sample, with_flash=with_flash, erp_schema=e2e.ERP_DB)
        for name, sid in ids.items():
            src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
            if src.kind == "gsheets":
                from tests.integration.run_world import _confirm_tabs

                _confirm_tabs(s, src, sample)
                continue
            src.config = e2e.config(name)
            credentials.store(s, ctx.key, cid, sid, {"password": "othor_ro_dev"})
        service.apply(s, e2e.retarget(sample_ontology(with_flash=with_flash)), actor=OWNER,
                      reason="Sample Business Model")  # fmt: skip
        service.confirm(s, actor=OWNER)
        # the sample's watches, as the install starts them (Business Model level 3)
        from tests.fixtures.sample_company.app_demo import start_watches
        from tests.fixtures.sample_us.ontology import watches

        start_watches(s, watches(), since=first, actor=OWNER)
        # U12: Brent added to the outside test, its months in the shared store (Enterprise)
        from tests.fixtures.sample_us.install import add_outside_tests, store_brent

        add_outside_tests(s, actor=OWNER, at=ctx.clock())
        store_brent(s)
        s.commit()
    return sf, ctx, cid, erp_url, dw_url


def run_nights(
    tmp: Path,
    nights: list[dt.date],
    erp_admin: str,
    dw_admin: str,
    *,
    with_flash: bool = False,
    on_night=None,
) -> Nights:
    sf, ctx, cid, erp_url, dw_url = setup(
        tmp, erp_admin, dw_admin, nights[0], with_flash=with_flash
    )
    got = Nights(ctx, cid)
    for night in nights:
        ctx = engine_ctx(sf, tmp, night)
        got.ctx = ctx
        if night != nights[0]:
            e2e.load_night(
                generate(as_of=night), erp_url, dw_url, ctx.settings.sample_dir / "sheets"
            )
        with ctx.sf() as s, tenant_scope(cid):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            r = orchestrator.start(
                s, company, kind="nightly", run_date=night, now=ctx.clock(), image_version="0.1.0"
            )
            s.commit()
            rid = r.id
        with tenant_scope(cid):
            status = orchestrator.execute(ctx, rid)
        assert status == "done", (night, status)
        got.runs[night] = rid
        if on_night is not None:
            on_night(got, night)
    return got


if (
    __name__ == "__main__"
):  # quick look: python -m tests.fixtures.sample_us.nights <tmp> <first> <last>
    import json

    from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN

    tmp = Path(sys.argv[1])
    tmp.mkdir(parents=True, exist_ok=True)
    a, b = (dt.date.fromisoformat(x) for x in sys.argv[2:4])
    days = [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]
    n = run_nights(tmp, days, ERP_ADMIN, DW_ADMIN, with_flash="--flash" in sys.argv)
    for night in days:
        f = n.out(night, "findings.json")
        print(
            night,
            json.dumps([(x["detector"], x["metric"], x["status"], x.get("state")) for x in f]),
        )
