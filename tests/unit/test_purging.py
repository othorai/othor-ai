# SPDX-License-Identifier: Apache-2.0
"""M18.3 on the built 1 Nov night: a deleted company's purge leaves no row in any tenant table
(specs, events, runs, briefs, sources, sessions…), no folder, and only a placeholder."""

from __future__ import annotations

import sqlalchemy as sa

from othor import closing, purging
from othor.core.models import Company, PlatformEvent
from othor.core.tenancy import system_scope, tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def test_a_real_night_purges_to_nothing(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    now = svc.clock()
    with svc.sf() as s, tenant_scope(cid):
        c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        closing.close(s, c, actor="test", now=now)
        s.commit()
    folder = svc.settings.company_dir(cid)
    assert folder.exists()
    with svc.sf() as s, system_scope("test: before"):
        before = {
            t.name: s.scalar(sa.select(sa.func.count()).select_from(t).where(t.c.company_id == cid))
            for t in purging.tenant_tables()
        }
    assert before["spec"] and before["event"] and before["run"] and before["finding"]
    later = now + closing.KEEP_FOR
    assert purging.tick(svc.sf, svc.settings, env.relay, later) == 1
    assert not folder.exists()
    with svc.sf() as s, system_scope("test: after"):
        for t in purging.tenant_tables():
            n = s.scalar(sa.select(sa.func.count()).select_from(t).where(t.c.company_id == cid))
            assert n == 0, t.name
        pe = s.scalars(
            sa.select(PlatformEvent).where(PlatformEvent.action == "company.purged")
        ).one()
        for name, n in before.items():
            assert pe.after["tables"].get(name, 0) == n, name
    # the company's host still 404s; the slug is free
    assert env.client.get(h + "/login", follow_redirects=False).status_code == 404


def test_the_website_sign_up_count_forgets_the_company(night):  # noqa: F811
    """0.42: othor.ai's sign-up count names the company's address; its purge deletes those rows
    (another company's stay). Only when the website plug-in is installed."""
    import datetime as dt
    import uuid

    import pytest

    from othor.core.models import Base

    signup = Base.metadata.tables.get("site_signup")
    if signup is None:
        pytest.skip("the website plug-in isn't installed (the open core alone)")
    env, _h, cid, _rid, svc = night
    now = svc.clock()
    with svc.sf() as s, system_scope("test"):
        slug = s.scalars(sa.select(Company.slug).where(Company.id == cid)).one()
        for sl in (slug, "someone-else"):
            s.execute(
                sa.insert(signup).values(
                    id=uuid.uuid4(),
                    at=now,
                    day=dt.date(2026, 11, 1),
                    visitor="v",
                    slug=sl,
                    linked=False,
                )
            )
        s.commit()
    with svc.sf() as s, tenant_scope(cid):
        c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        closing.close(s, c, actor="test", now=now)
        s.commit()
    assert purging.tick(svc.sf, svc.settings, env.relay, now + closing.KEEP_FOR) == 1
    with svc.sf() as s, system_scope("test"):
        assert list(s.scalars(sa.select(signup.c.slug))) == ["someone-else"]
