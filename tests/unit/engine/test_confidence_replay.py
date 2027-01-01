# SPDX-License-Identifier: Apache-2.0
"""Forecast replay on a synthetic night, following the fixture in #315."""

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
from othor.engine.ledger import sha
from othor.engine.models import Run
from othor.engine.replay import replay
from othor.engine.store import Point, RunFiles, read_json, write_json, write_points
from othor.ontology.models import Spec

RUN_DATE = dt.date(2027, 1, 1)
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
    },
}


def _night(sf, cid, tmp_path, named: bool):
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
    pts = [
        Point("rev", "month", "", None, dt.date(2026, i, 1), Decimal(10 if i <= 6 else 0))
        for i in range(1, 11)
    ]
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
    if named:
        assert read_json(files.inputs / orch.CONTEXT)["confidence_rules"] == 2
    else:
        context = read_json(files.inputs / orch.CONTEXT)
        context.pop("confidence_rules", None)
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


@pytest.mark.parametrize(("named", "mape"), [(False, "0.0000"), (True, None)])
def test_replay_keeps_the_sealed_percentage_error(
    session_factory, two_companies, tmp_path, named, mape
):
    cid, _ = two_companies
    with tenant_scope(cid):
        ctx, run_id, doc = _night(session_factory, cid, tmp_path, named)
        choice = doc["selection"]["rev|month"]
        assert choice["mape"] == mape
        assert all(score["mape"] == mape for score in choice["method_scores"].values())
        got = replay(ctx, run_id)
    assert got.ok, got.diff
