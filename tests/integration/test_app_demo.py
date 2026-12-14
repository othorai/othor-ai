# SPDX-License-Identifier: Apache-2.0
"""`make demo`'s installer: Indigo Thread set up as an owner would leave onboarding, once."""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from othor.connectors import credentials
from othor.connectors.models import Source
from othor.core.models import Company, Membership, SetupState
from othor.core.tenancy import system_scope, tenant_scope
from othor.ontology import service
from tests.fixtures.sample_company import app_demo
from tests.integration.run_world import engine_ctx


def _ctx(tmp_path):
    from othor.core.db import make_engine, make_session_factory
    from othor.migrations.runner import upgrade

    url = f"sqlite:///{tmp_path / 'meta.db'}"
    upgrade(url)
    return engine_ctx(make_session_factory(make_engine(url)), tmp_path)


def test_installs_the_sample_company_once(tmp_path):
    ctx = _ctx(tmp_path)
    first = app_demo.install(ctx)
    assert first.created
    again = app_demo.install(ctx)
    assert not again.created and again.company_id == first.company_id

    with ctx.sf() as s, system_scope("test"):
        assert s.scalars(sa.select(sa.func.count()).select_from(Company)).one() == 1
    with ctx.sf() as s, tenant_scope(first.company_id):
        assert service.confirmed(s)
        assert s.scalars(sa.select(SetupState)).one().current_step == "done"
        assert s.scalars(sa.select(Membership)).one().role == "owner"
        sources = {x.name: x for x in s.scalars(sa.select(Source))}
        assert set(sources) == {"erp_db", "sales_dw"}
        # the hosts the app and worker containers reach, through the read-only login
        assert sources["erp_db"].config["host"] == "erp-db"
        assert sources["sales_dw"].config["user"] == "othor_ro"
        for src in sources.values():
            got = credentials.load(s, ctx.key, first.company_id, src.id)
            assert got["password"] == app_demo.PASSWORD


@pytest.mark.parametrize(("currency", "tz"), [("USD", "America/New_York"), ("INR", "Asia/Kolkata")])
def test_the_currency_sets_the_time_zone(tmp_path, currency, tz):
    """USD by default for the public demo, INR on request (owner, 25 Nov 2026)."""
    ctx = _ctx(tmp_path)
    kw = {} if currency == "USD" else {"currency": currency}
    got = app_demo.install(ctx, **kw)
    assert got.currency == currency and got.user_id is not None
    with ctx.sf() as s, system_scope("test"):
        c = s.scalars(sa.select(Company)).one()
        assert (c.currency, c.timezone) == (currency, tz)
    # a second make demo leaves the company as it is, whatever it asks for
    again = app_demo.install(ctx, currency="INR" if currency == "USD" else "USD")
    assert not again.created and again.currency == currency and again.user_id == got.user_id


def test_only_dollars_or_rupees(tmp_path):
    with pytest.raises(ValueError):
        app_demo.install(_ctx(tmp_path), currency="EUR")


def test_the_demo_company_is_paused_so_the_worker_runs_no_night_of_its_own(tmp_path):
    """#212 (30 Nov 2026): the sample's data ends 4 Nov; with the company live the worker queued
    a nightly for today's date after 02:00 and that run became the newest brief. Paused, the
    scheduler (and the catch-up, the 06:00 delivery) leave it alone; `othor demo` runs 1 Nov."""
    import datetime as dt

    from othor.engine import scheduler

    ctx = _ctx(tmp_path)
    got = app_demo.install(ctx)
    with ctx.sf() as s, system_scope("test"):
        assert s.scalars(sa.select(Company.paused)).one() is True
    now = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.UTC)  # past 02:00 in New York
    assert scheduler.tick(ctx.sf, now) == []
    assert scheduler.catch_up(ctx.sf, now) == []
    # a demo made before the fix is paused on the next make demo, once
    with ctx.sf() as s, system_scope("test"):
        s.scalars(sa.select(Company)).one().paused = False
        s.commit()
    assert app_demo.hold(ctx, got.company_id) is True
    assert app_demo.hold(ctx, got.company_id) is False
    assert scheduler.tick(ctx.sf, now) == []


def test_the_brief_link_opens_the_night_it_ran(tmp_path):
    """#212: make demo ends with the 1 Nov brief's own link (the default brief, that date)."""
    from othor.briefs.models import Brief

    ctx = _ctx(tmp_path)
    got = app_demo.install(ctx)
    assert app_demo.brief_path(ctx, got.company_id, "2026-11-01") == "/brief"  # none yet
    with ctx.sf() as s, tenant_scope(got.company_id):
        other = Brief(company_id=got.company_id, name="Weekly", position=1)
        main = Brief(company_id=got.company_id, name="Leadership", position=0, is_default=True)
        s.add_all([other, main])
        s.flush()
        bid = main.id
        s.commit()
    assert app_demo.brief_path(ctx, got.company_id, "2026-11-01") == (
        f"/brief/{bid}?date=2026-11-01"
    )
