# SPDX-License-Identifier: Apache-2.0
"""Plans (owner, 16 Dec 2026): every Enterprise Edition feature meets the company's plan in one
place (`othor_ee._gated`). A route, a hook or a job that escapes it would let a Free company use
a Growth feature; a feature missing from the plan table would be locked for every plan."""

from __future__ import annotations

import pytest

from othor import plans
from othor.core import licence
from othor.core.config import Settings
from tests.conftest import _TEST_SIGNER

ee = pytest.importorskip("othor_ee")


def _all() -> Settings:
    key = licence.sign(
        _TEST_SIGNER[0],  # type: ignore[arg-type]
        {
            "id": "lic_gate",
            "customer": "Tests",
            "edition": "enterprise",
            "features": ["multi_company", *sorted(ee.FEATURES)],
            "limits": {},
            "issued": "2026-01-01",
            "expires": None,
        },
    )
    return Settings(_env_file=None, env="test", licence=key)  # type: ignore[call-arg]


def test_every_feature_is_on_a_plan() -> None:
    on_a_plan = plans.FEATURES[plans.SCALE]
    assert set(ee.FEATURES) <= on_a_plan, sorted(set(ee.FEATURES) - on_a_plan)


def test_every_route_hook_and_job_meets_the_plan() -> None:
    from fastapi.routing import APIRoute

    p = ee.plugin(_all())
    routes = [r for router in p.routers for r in router.routes]
    assert routes
    for r in routes:
        assert isinstance(r, APIRoute), f"{r!r} isn't checked against the plan"
        first = r.dependencies[0].dependency if r.dependencies else None
        assert getattr(first, "__qualname__", "").startswith("gate."), r.path
    for fn in (*p.after_seal, *p.after_scan, *p.jobs.values()):
        assert hasattr(fn, "__wrapped__"), fn
    assert all(n.feature in ee.FEATURES for n in p.nav)


def test_a_locked_feature_names_its_plan() -> None:
    from othor.web.plan_gate import LOCKS

    for name in LOCKS:
        assert plans.first_plan(name) in (plans.GROWTH, plans.SCALE), name
    shown = {n.feature for n in ee.plugin(_all()).nav} - plans.FEATURES[plans.FREE]
    assert shown <= set(LOCKS), sorted(shown - set(LOCKS))
