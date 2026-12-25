# SPDX-License-Identifier: Apache-2.0
"""A run replays with the goal rules it was made with (#314): a night sealed before its context
named them keeps the projection it had, and one made now keeps the new one. A small night on
synthetic points, through the run's own steps and `replay`; no sample sources needed."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

import pytest

from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from othor.engine import orchestrator as orch
from othor.engine.context import EngineContext
from othor.engine.forecast.goals_v2 import sealed_goal_rules
from othor.engine.ledger import sha
from othor.engine.models import Run
from othor.engine.replay import replay
from othor.engine.store import Point, RunFiles, read_json, write_json, write_points
from othor.ontology.models import Spec

RUN_DATE = dt.date(2027, 1, 1)
MONTHS = [dt.date(2023 + (m + 3) // 12, (m + 3) % 12 + 1, 1) for m in range(45)]  # to Dec 2026
WEEKS = [dt.date(2023, 4, 3) + dt.timedelta(weeks=i) for i in range(195)]  # a range needs weeks
SPEC = {
    "sources": {"erp": {}},
    "metrics": {
        "rev": {
            "name": "Net revenue",
            "status": "active",
            "type": "base",
            "kind": "flow",
            "agg": "sum",
            "unit": "inr",
            "grain": "month",
            "source": "erp",
        }
    },
    "order": ["rev"],
    "forecast": {
        "headline": ["rev"],
        "goals": [
            {
                "key": "fy28",
                "name": "Net revenue",
                "metric": "rev",
                "target": "1400",
                "direction": "at_least",
                "by": "2028-03-31",
                "aggregate": "fiscal_year_total",
            }
        ],
    },
}


def _night(sf, cid, tmp_path, named: bool):
    """The night of 1 Jan 2027, sealed. `named` False: its context names no goal rules, as every
    context stored before they were kept."""
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    now = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)
    ctx = EngineContext(settings, sf, key, clock=lambda: now)
    spec = Spec(ontology_version=1, compiler_version="t", compiled=SPEC, hash="h" * 64)
    run = Run(
        id=uuid.uuid4(), number=1, kind="fixture", run_date=RUN_DATE, image_version="t"
    )  # a fixture run forecasts, and has no Sweep
    run.started_at = now
    with sf() as s:
        s.add(spec)
        s.flush()
        run.spec_id = spec.id
        s.add(run)
        s.commit()
        s.refresh(spec)
        s.refresh(run)
        s.expunge_all()
    files = RunFiles(settings.runs_dir(cid), run.id)
    pts = [Point("rev", "month", "", None, m, Decimal(100 + i % 3)) for i, m in enumerate(MONTHS)]
    pts += [Point("rev", "week", "", None, w, Decimal(23 + i % 3)) for i, w in enumerate(WEEKS)]
    write_points(files.source_points("erp"), pts)
    write_json(files.source_meta("erp"), {"status": "read"})
    info = orch.RunInfo(
        id=run.id,
        company_id=cid,
        number=1,
        kind="fixture",
        run_date=RUN_DATE,
        scope=None,
        spec=SPEC,
        files=files,
        prev=None,
    )
    orch._write_context(ctx, info)
    if not named:
        context = read_json(files.inputs / orch.CONTEXT)
        context.pop("goal_rules", None)
        write_json(files.inputs / orch.CONTEXT, context)
    orch.derive(info, spec)
    orch.forecast_step(info)
    with sf() as s:
        sealed = s.get(Run, run.id)
        sealed.input_hash = sha(files.manifest.read_bytes())
        sealed.output_hash = sha(files.outputs_json.read_bytes())
        sealed.status = "done"
        s.commit()
    return ctx, run.id, read_json(files.outputs / orch.FORECASTS)


@pytest.mark.parametrize(("named", "months"), [(False, 15), (True, 12)])
def test_a_night_replays_with_the_goal_rules_it_was_made_with(
    session_factory, two_companies, tmp_path, named, months
):
    cid, _ = two_companies
    with tenant_scope(cid):
        ctx, run_id, doc = _night(session_factory, cid, tmp_path, named)
        for goals in ("goals", "goals_v2", "goals_shown"):  # about 100 a month
            assert round(float(doc[goals][0]["projection"]) / 101) == months, goals
        got = replay(ctx, run_id)
    assert got.ok, got.diff


def test_a_context_that_names_no_goal_rules_ran_the_first():
    assert sealed_goal_rules(None) == sealed_goal_rules({}) == 1
    assert sealed_goal_rules({"goal_rules": 2}) == 2
