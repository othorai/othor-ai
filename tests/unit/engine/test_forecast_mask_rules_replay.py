# SPDX-License-Identifier: Apache-2.0
"""A run replays with the forecast pattern-mask rules it was made with (#344): a single-customer
pause or single-plant shutdown no longer masks unrelated metrics, plants or company-wide totals,
while a night sealed before `forecast_mask_rules` existed keeps rules 1 so it replays byte for
byte."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from othor.engine import orchestrator as orch
from othor.engine.context import EngineContext
from othor.engine.forecast import covered
from othor.engine.forecast import store as fstore
from othor.engine.forecast.ahead import known_ahead, sealed_mask_rules
from othor.engine.ledger import sha
from othor.engine.models import Run
from othor.engine.replay import replay
from othor.engine.store import Point, RunFiles, read_json, write_json, write_points
from othor.ontology.models import Spec

RUN_DATE = dt.date(2026, 12, 15)
MONTHS = [dt.date(2023 + (m + 3) // 12, (m + 3) % 12 + 1, 1) for m in range(44)]  # to Nov 2026
WEEKS = [dt.date(2023, 4, 3) + dt.timedelta(weeks=i) for i in range(193)]  # to 7 Dec 2026
SPEC = {
    "sources": {"erp": {}},
    "pattern_rule": 2,
    "metrics": {
        "net_revenue": {
            "name": "Net revenue",
            "area": "Sales",
            "status": "active",
            "type": "base",
            "kind": "flow",
            "agg": "sum",
            "unit": "inr",
            "grain": "month",
            "source": "erp",
            "breakdowns": ["plant", "customer"],
        },
        "receivables": {
            "name": "Receivables",
            "area": "Finance",
            "status": "active",
            "type": "base",
            "kind": "snapshot",
            "agg": "last",
            "unit": "inr",
            "grain": "day",
            "source": "erp",
            "breakdowns": ["customer"],
        },
    },
    "breakdowns": {"plant": {}, "customer": {"entity": True}},
    "suppressions": [
        {
            "key": "pause_skarfab",
            "name": "Skarfab paused",
            "window": {"kind": "range", "start": "2026-10-09", "end": "2026-12-01"},
            "entity": "Skarfab",
            "answered_on": "2026-10-15",
        },
        {
            "key": "surat_shutdown",
            "name": "Surat plant shutdown",
            "window": {"kind": "annual", "start": "08-10", "end": "08-24"},
            "settle_days": 7,
            "plant": "Surat",
            "confirmed": True,
        },
    ],
    "order": ["net_revenue", "receivables"],
    "forecast": {"headline": ["net_revenue", "receivables"], "goals": []},
}


def test_a_context_that_names_no_mask_rules_ran_the_first() -> None:
    assert sealed_mask_rules(None) == sealed_mask_rules({}) == 1
    assert sealed_mask_rules({"forecast_mask_rules": 2}) == 2


def test_entity_pause_and_plant_shutdown_respect_scope_under_rules_2() -> None:
    oct_nov_dec = [dt.date(2026, 10, 1), dt.date(2026, 11, 1), dt.date(2026, 12, 1)]
    pause_weeks = [dt.date(2026, 10, 12), dt.date(2026, 10, 19), dt.date(2026, 11, 2)]
    aug_weeks = [dt.date(2026, 8, 10), dt.date(2026, 8, 17)]

    # Rules 1 (legacy replay): single-customer pause masked every headline metric & month.
    assert fstore._mask(SPEC, "net_revenue", oct_nov_dec, "month", mask_rules=1) == [
        True,
        True,
        True,
    ]
    assert fstore._mask(SPEC, "receivables", pause_weeks, "week", mask_rules=1) == [
        True,
        True,
        True,
    ]

    # Rules 2 (new): single-customer pause never masks company-wide totals.
    assert fstore._mask(SPEC, "net_revenue", oct_nov_dec, "month", mask_rules=2) == [
        False,
        False,
        False,
    ]
    assert fstore._mask(SPEC, "receivables", pause_weeks, "week", mask_rules=2) == [
        False,
        False,
        False,
    ]
    # Single-customer pause still masks that customer's own series, not another customer's.
    assert fstore._mask(
        SPEC, "net_revenue", oct_nov_dec, "month", breakdown_value="Skarfab", mask_rules=2
    ) == [True, True, True]
    assert fstore._mask(
        SPEC, "net_revenue", oct_nov_dec, "month", breakdown_value="Acme", mask_rules=2
    ) == [False, False, False]

    # Single-plant shutdown masks company total of a plant-broken-down metric, never receivables.
    assert fstore._mask(SPEC, "net_revenue", aug_weeks, "week", mask_rules=2) == [True, True]
    assert fstore._mask(SPEC, "receivables", aug_weeks, "week", mask_rules=2) == [False, False]
    assert fstore._mask(
        SPEC, "net_revenue", aug_weeks, "week", breakdown_value="Surat", mask_rules=2
    ) == [True, True]
    assert fstore._mask(
        SPEC, "net_revenue", aug_weeks, "week", breakdown_value="Coimbatore", mask_rules=2
    ) == [False, False]


def test_known_ahead_respects_entity_and_plant_scope() -> None:
    periods = [dt.date(2024, 1, 1) + dt.timedelta(weeks=i) for i in range(110)]
    values = [100.0] * 110
    future = [dt.date(2026, 8, 10)]

    # Rules 1 attaches Surat's shutdown to unrelated receivables (no plant breakdown).
    old_rec = known_ahead(SPEC, "receivables", "week", periods, values, future, mask_rules=1)
    assert future[0].isoformat() in old_rec

    # Rules 2 skips receivables, keeps Surat's shutdown on net_revenue (has plant breakdown).
    new_rec = known_ahead(SPEC, "receivables", "week", periods, values, future, mask_rules=2)
    assert new_rec == {}
    new_rev = known_ahead(SPEC, "net_revenue", "week", periods, values, future, mask_rules=2)
    assert [e["key"] for e in new_rev[future[0].isoformat()]] == ["surat_shutdown"]

    # Entity pause never attaches to company-wide net_revenue under rules 2.
    pause_future = [dt.date(2026, 10, 12)]
    assert (
        known_ahead(SPEC, "net_revenue", "week", periods, values, pause_future, mask_rules=2) == {}
    )
    old_pause = known_ahead(
        SPEC, "net_revenue", "week", periods, values, pause_future, mask_rules=1
    )
    assert [e["key"] for e in old_pause[pause_future[0].isoformat()]] == ["pause_skarfab"]


def test_covered_part_forecasts_pass_breakdown_value_for_masking() -> None:
    start = dt.date(2025, 1, 6)
    pts: list[Point] = []
    # Leave 5 unmasked origins in the last 12 weeks (>= MIN_ORIGINS=4) while ending on the dip.
    pause_start, pause_end = dt.date(2026, 10, 26), dt.date(2026, 12, 13)
    for i in range(101):  # 2025-01-06 through 2026-12-07
        d = start + dt.timedelta(weeks=i)
        v = 10.0 if pause_start <= d <= pause_end else 200.0 + (i % 4) * 5.0
        for plant in ("Surat", "Coimbatore"):
            pts.append(Point("net_revenue", "week", "plant", plant, d, Decimal(str(v))))
    spec = {
        **SPEC,
        "suppressions": [
            {
                "key": "pause_surat_only",
                "name": "Surat paused",
                "window": {
                    "kind": "range",
                    "start": pause_start.isoformat(),
                    "end": pause_end.isoformat(),
                },
                "plant": "Surat",
                "confirmed": True,
            }
        ],
    }
    parts = [
        {"metric": "net_revenue", "breakdown": "plant", "value": "Surat"},
        {"metric": "net_revenue", "breakdown": "plant", "value": "Coimbatore"},
    ]
    doc = covered.doc(spec, dt.date(2026, 12, 15), pts, parts, mask_rules=2)
    surat_p50 = float(doc["horizon"]["net_revenue|week|plant=Surat"][0]["p50"])
    coim_p50 = float(doc["horizon"]["net_revenue|week|plant=Coimbatore"][0]["p50"])
    # Surat's drop is masked out (stays near 200); Coimbatore's identical drop is NOT masked.
    assert surat_p50 > coim_p50 + 50.0
    # Under rules 1 (legacy replay), Surat's plant scope was ignored so both matched.
    legacy = covered.doc(spec, dt.date(2026, 12, 15), pts, parts, mask_rules=1)
    assert (
        legacy["horizon"]["net_revenue|week|plant=Coimbatore"][0]["p50"]
        == legacy["horizon"]["net_revenue|week|plant=Surat"][0]["p50"]
    )


def _night(sf, cid, tmp_path, named: bool):
    settings = Settings(_env_file=None, env="test", data_dir=tmp_path, db_url="sqlite://")
    key = InstanceKey.load_or_create(tmp_path / "instance.key", allow_create=True)
    now = dt.datetime(2026, 12, 15, tzinfo=dt.UTC)
    ctx = EngineContext(settings, sf, key, clock=lambda: now)
    spec = Spec(ontology_version=1, compiler_version="t", compiled=SPEC, hash="h" * 64)
    run = Run(id=uuid.uuid4(), number=1, kind="fixture", run_date=RUN_DATE, image_version="t")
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
    # Sharp drop during Oct–Nov 2026 so rules 1 (masks Skarfab pause globally) vs rules 2 diverge.
    pts = [
        Point(
            "net_revenue",
            "month",
            "",
            None,
            m,
            Decimal(10 if m >= dt.date(2026, 10, 1) else 200 + (i % 5)),
        )
        for i, m in enumerate(MONTHS)
    ]
    pts += [
        Point(
            "net_revenue",
            "week",
            "",
            None,
            w,
            Decimal(3 if dt.date(2026, 10, 9) <= w <= dt.date(2026, 12, 1) else 50 + (i % 4)),
        )
        for i, w in enumerate(WEEKS)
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
    if not named:
        context = read_json(files.inputs / orch.CONTEXT)
        context.pop("forecast_mask_rules", None)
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


def test_a_night_replays_with_the_mask_rules_it_was_made_with(
    session_factory, two_companies, tmp_path
) -> None:
    cid_old, cid_new = two_companies
    with tenant_scope(cid_old):
        ctx_old, old_id, old_doc = _night(session_factory, cid_old, tmp_path / "old", named=False)
        old_replay = replay(ctx_old, old_id)
    with tenant_scope(cid_new):
        ctx_new, new_id, new_doc = _night(session_factory, cid_new, tmp_path / "new", named=True)
        new_replay = replay(ctx_new, new_id)
    old_row = next(r for r in old_doc["rows"] if not r["reconstructed"] and r["grain"] == "month")
    new_row = next(r for r in new_doc["rows"] if not r["reconstructed"] and r["grain"] == "month")
    # Rules 1 masked the Oct–Nov dip on company-wide revenue; rules 2 does not.
    assert float(old_row["point"]) > float(new_row["point"]) + 50.0
    assert old_replay.ok, old_replay.diff
    assert new_replay.ok, new_replay.diff
