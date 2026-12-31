# SPDX-License-Identifier: Apache-2.0
"""A column marked personal between two nights (#425): the second night runs, without the number
on it, never reads the column, and both nights replay byte for byte."""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

from othor.connectors.models import RunQuery, SourceColumn, SourceTable
from othor.connectors.sql.query_log import identifiers
from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from othor.engine import orchestrator
from othor.engine.models import Run
from othor.engine.replay import replay
from othor.ontology.models import Spec
from tests.integration.run_world import NOW, confirm_sample, engine_ctx, require_sources


def _night(ctx, cid, day: dt.date):
    with ctx.sf() as s, tenant_scope(cid):
        company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        run = orchestrator.start(
            s, company, kind="nightly", run_date=day, now=NOW, image_version="test"
        )
        s.commit()
        rid = run.id
    with tenant_scope(cid):
        return rid, orchestrator.execute(ctx, rid)


def test_the_night_goes_on_without_the_number(
    session_factory, two_companies, sample, tmp_path, sqlite_only, sample_sources_seeded
):
    require_sources()
    cid, _ = two_companies
    ctx = engine_ctx(session_factory, tmp_path)
    confirm_sample(ctx, cid, sample)
    first, status = _night(ctx, cid, dt.date(2026, 11, 1))
    assert status == "done"
    with ctx.sf() as s, tenant_scope(cid):
        t = s.scalars(sa.select(SourceTable).where(SourceTable.name == "bank_ledger")).one()
        c = s.scalars(
            sa.select(SourceColumn).where(
                SourceColumn.table_id == t.id, SourceColumn.name == "balance"
            )
        ).one()
        c.is_personal = True  # what an update's migration does
        s.commit()
    second, status = _night(ctx, cid, dt.date(2026, 11, 2))
    assert status == "done"
    with ctx.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == second)).one()
        doc = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one().compiled
        assert doc["left_out"] == ["cash_balance"]
        asked = s.scalars(sa.select(RunQuery).where(RunQuery.run_id == second)).all()
        assert asked and not any("bank_ledger" in identifiers(q.sql) for q in asked)
    with tenant_scope(cid):
        assert replay(ctx, first).ok
        assert replay(ctx, second).ok
