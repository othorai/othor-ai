# SPDX-License-Identifier: Apache-2.0
"""Bimodal average and process artefact: planted shapes fire (and have no money: below
materiality until a target is set); clean twins don't; missing records → needs."""

import numpy as np

from othor.engine.detectors.dip import dip
from othor.engine.detectors.distributions import artefact, bimodal
from othor.engine.detectors.mixture import best
from tests.detectors.dip_reference import dip_lp
from tests.detectors.synth import context, spec


def _ctx(values):
    return context(
        spec(),
        [],
        {
            "distributions": [
                {"key": "aov", "metric": "average_order_value", "values": [str(v) for v in values]}
            ]
        },
    )


def test_two_groups_of_orders_fire_with_no_money():
    r = np.random.default_rng(1)
    v = np.concatenate(
        [r.lognormal(np.log(40_000), 0.3, 1500), r.lognormal(np.log(300_000), 0.3, 600)]
    )
    (res,), cov = bimodal(_ctx(v))
    assert float(res.p_value) <= 0.002 and res.money is None and len(res.slots["groups"]) == 2
    lo, hi = sorted(float(g["typical"]) for g in res.slots["groups"])
    assert 35_000 < lo < 46_000 and 260_000 < hi < 345_000 and cov.status == "ran"


def test_one_group_does_not_fire():
    for seed in range(5):
        v = np.random.default_rng(10 + seed).lognormal(np.log(80_000), 0.6, 2000)
        (res,), _ = bimodal(_ctx(v))
        assert float(res.p_value) > 0.01, seed


def test_dip_matches_the_exact_reference_and_known_values():
    rng = np.random.default_rng(7)
    for _ in range(60):
        x = np.unique(np.round(rng.normal(size=int(rng.integers(4, 13))), 9))
        assert abs(dip(x) - dip_lp(x)) < 1e-7
    assert abs(dip(np.arange(10.0)) - 1 / 20) < 1e-12  # the minimum, 1/(2n)
    assert abs(dip(np.array([0, 1e-9, 1, 1 + 1e-9])) - 0.25) < 1e-6  # two equal atoms
    x = rng.normal(size=50)
    assert abs(dip(3 * x + 7) - dip(x)) < 1e-12  # affine invariance


def test_mixture_is_deterministic_and_prefers_two_groups_only_when_there_are_two():
    r = np.random.default_rng(2)
    two = np.concatenate([r.normal(0, 1, 500), r.normal(6, 1, 500)])
    a, _ = best(two)
    b, _ = best(two)
    assert a == b and a.k == 2 and abs(a.means[0]) < 0.3 and abs(a.means[1] - 6) < 0.3
    assert best(r.normal(0, 1, 1000))[0].k == 1


def _thr(below, above, events=1000):
    return context(
        spec(),
        [],
        {
            "thresholds": [
                {
                    "key": "approval",
                    "label": "approval limit",
                    "limit": "500000",
                    "band": "50000",
                    "below": below,
                    "above": above,
                    "events": events,
                }
            ]
        },
    )


def test_a_pile_up_under_the_limit_fires_with_no_money():
    (res,), _ = artefact(_thr(80, 20))
    assert float(res.p_value) < 1e-6 and res.money is None and res.strong


def test_a_smooth_density_and_missing_records():
    (res,), _ = artefact(_thr(52, 48))
    assert float(res.p_value) > 0.01
    (res,), _ = artefact(_thr(80, 20, events=150))
    assert not res.eligible and res.reason == "insufficient events"
    for fn, needs in ((artefact, "threshold"), (bimodal, "distribution")):
        out, cov = fn(context(spec(), [], {}))
        assert out == [] and cov.needs == needs


# --- version 2 (#426, #427; 18 Dec 2026) --------------------------------------------------------

import dataclasses  # noqa: E402
import functools  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

from othor.engine.detectors import dip as dip_mod  # noqa: E402
from othor.engine.detectors import distributions  # noqa: E402
from othor.engine.detectors.distributions import thin  # noqa: E402
from othor.engine.detectors.mixture import two  # noqa: E402

DAYS = json.loads((Path(__file__).parent / "days_to_pay_fy26.json").read_text())["days"]


def _fast_dip(monkeypatch):
    # 199 seeded uniforms instead of 999, so a hundred series run in seconds (p ≥ 1/200)
    monkeypatch.setattr(dip_mod, "p_value", functools.partial(dip_mod.p_value, samples=199))


def _as(ctx, version):
    return dataclasses.replace(ctx, versions={"bimodal_average": version})


def _fires(res) -> bool:
    return res.p_value is not None and float(res.p_value) <= 0.01


def test_v2_whole_numbers_in_one_group_rarely_fire(monkeypatch):
    # #426: whole days tie heavily; version 1 read the ties as steps and called one group two
    _fast_dip(monkeypatch)
    r = np.random.default_rng(20261218)
    fires = 0
    for _ in range(100):
        (res,), _ = bimodal(_ctx(np.round(r.normal(38, 6, 589))))
        assert res.version == "2"
        fires += _fires(res)
    assert fires <= 2, fires


def test_v1_still_reads_whole_numbers_as_made(monkeypatch):
    # a night made with version 1 replays with version 1: the old reading, ties and all
    _fast_dip(monkeypatch)
    r = np.random.default_rng(20261218)
    fires = 0
    for _ in range(20):
        (res,), _ = bimodal(_as(_ctx(np.round(r.normal(38, 6, 589))), "1"))
        assert res.version == "1"
        fires += _fires(res)
    assert fires >= 5, fires


def test_v2_two_groups_of_whole_days_still_fire(monkeypatch):
    _fast_dip(monkeypatch)
    r = np.random.default_rng(3)
    v = np.round(np.concatenate([r.normal(22, 5, 450), r.normal(80, 12, 150)])).clip(1)
    (res,), _ = bimodal(_ctx(v))
    assert _fires(res) and len(res.slots["groups"]) == 2
    lo, hi = sorted(float(g["typical"]) for g in res.slots["groups"])
    assert 17 < lo < 28 and 65 < hi < 95


def test_v2_spreading_is_deterministic_and_leaves_continuous_values_alone():
    v = np.round(np.random.default_rng(4).normal(38, 6, 300))
    a = distributions.spread(v, np.random.default_rng(9))
    b = distributions.spread(v, np.random.default_rng(9))
    assert np.array_equal(a, b) and np.all(np.abs(a - v) <= 0.5) and np.all(a > 0)
    c = np.random.default_rng(5).lognormal(10, 0.5, 300)  # no ties: not on a grid
    assert np.array_equal(distributions.spread(c, np.random.default_rng(9)), c)
    g = np.round(np.random.default_rng(6).normal(100, 20, 300) / 5) * 5  # a grid of 5s
    s = distributions.spread(g, np.random.default_rng(9))
    assert np.all(np.abs(s - g) <= 2.5) and len(np.unique(s)) == len(s)


def test_v2_mixture_finds_the_better_split_from_several_starts():
    # #427: one start (25th/75th percentiles) settled on 66/34 at ~22 d and ~73 d (BIC 914);
    # the better split is 75/25 at ~21 d and ~122 d (BIC ~686)
    lv = thin(np.log(np.asarray(DAYS, float)))
    old = two(lv)
    new = two(lv, starts=distributions.STARTS)
    assert abs(old.weights[0] - 0.66) < 0.02 and old.bic > 900
    assert abs(new.weights[0] - 0.75) < 0.02 and new.bic < 700
    assert 19 < np.exp(new.means[0]) < 24 and 110 < np.exp(new.means[1]) < 135
    assert two(lv, starts=distributions.STARTS) == new  # deterministic


def test_v2_mixture_keeps_the_easy_cases():
    r = np.random.default_rng(2)
    two_groups = np.concatenate([r.normal(0, 1, 500), r.normal(6, 1, 500)])
    a, _ = best(two_groups, starts=distributions.STARTS)
    assert a.k == 2 and abs(a.means[0]) < 0.3 and abs(a.means[1] - 6) < 0.3
    assert best(r.normal(0, 1, 1000), starts=distributions.STARTS)[0].k == 1


def test_the_artefact_check_keeps_version_1():
    (res,), _ = artefact(_thr(80, 20))
    assert res.version == "1"
