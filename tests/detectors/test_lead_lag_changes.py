# SPDX-License-Identifier: Apache-2.0
"""Lead/lag version 2 (owner, 10 Dec 2026): the night tests week-to-week changes, not levels,
and judges its leads on their own (its own pool, every shuffle beaten), never in the night's
Benjamini–Hochberg pool. Version 1 (levels, the inside pool) replays as made.

The simulation reuses long read #11's setup (othor-gtm blog-assets/src-lead-lag/sim.py, seed
20261209): two unrelated numbers as white noise, with carry-over (AR 0.6), as random walks, and
as weekly changes; 300 pairs each, 61 weeks (the check reads 2 × 26 + 8 weeks of changes).
On the old reading of levels, random walks fired about 3 in 10 (p ≤ 0.001: 0.32 here)."""

from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal
from typing import Any

import numpy as np
import pytest

from othor.engine import detect
from othor.engine.detectors.base import Coverage, Result
from othor.engine.detectors.pairs import (
    LEADLAG,
    LEADLAG_VERSION,
    LEADS_P,
    PERMUTATIONS,
    lead_lag,
    lead_test,
)
from tests.detectors.synth import context, noise, points, spec, weeks

SEED = 20261209
K = 300
N = 61  # weeks of levels: 60 week-to-week changes, as the check reads
W = weeks(80)


def _ar1(n: int, phi: float, sd: float, g: np.random.Generator) -> np.ndarray:
    e = g.normal(0, sd, n)
    out = np.zeros(n)
    for t in range(n):
        out[t] = (phi * out[t - 1] if t else 0) + e[t]
    return out


CASES = {
    "noise": lambda g: (g.normal(0, 1, N), g.normal(0, 1, N)),
    "carry-over": lambda g: (_ar1(N, 0.6, 1, g), _ar1(N, 0.6, 1, g)),
    "random walk": lambda g: (np.cumsum(g.normal(0, 1, N)), np.cumsum(g.normal(0, 1, N))),
    "weekly changes": lambda g: (
        np.diff(np.cumsum(g.normal(0, 1, N + 1))),
        np.diff(np.cumsum(g.normal(0, 1, N + 1))),
    ),
}


def _alarm_rate(make: Any, changes: bool) -> float:
    g = np.random.default_rng(SEED + 5)
    hits = 0
    for _ in range(K):
        x, y = make(g)
        _, _, p = lead_test(x, y, g, 8, changes=changes)
        hits += p <= float(LEADS_P)
    return hits / K


@pytest.mark.parametrize("case", sorted(CASES))
def test_two_unrelated_numbers_rarely_look_like_a_lead(case: str) -> None:
    """About 1 in 100 at most, on every kind of unrelated pair (300 pairs each)."""
    assert _alarm_rate(CASES[case], changes=True) <= 0.02, case


def test_levels_of_random_walks_were_the_drift():
    """What version 1 did: the same shuffles on levels fire on drifting numbers about 3 in 10."""
    assert _alarm_rate(CASES["random walk"], changes=False) >= 0.2


def _enquiries_orders(g: np.random.Generator, w: int = 70) -> tuple[np.ndarray, np.ndarray]:
    """Long read #11's planted lead: enquiries lead orders by 3 weeks."""
    wk = np.arange(w)
    season = 1 + 0.12 * np.sin(2 * np.pi * (wk - 10) / 52)
    enq = np.round(140 * season * np.exp(_ar1(w, 0.5, 0.13, g)))
    orders = np.array(
        [0.42 * (enq[t - 3] if t >= 3 else enq[0]) * np.exp(g.normal(0, 0.10)) for t in range(w)]
    )
    return enq, orders


def test_a_true_planted_lead_is_still_found():
    g = np.random.default_rng(SEED + 1)
    found = 0
    for _ in range(100):
        x, y = _enquiries_orders(g)
        lag, _, p = lead_test(x, y, g, 8)
        found += lag == 3 and p <= float(LEADS_P)
    assert found >= 95


# --- the detector ------------------------------------------------------------------------------


def _ctx(a: np.ndarray, b: np.ndarray):
    sp = spec(
        freight={"kind": "flow", "unit": "inr", "agg": "sum"},
        metres={"kind": "flow", "unit": "metres", "agg": "sum"},
    )
    sp["pairs"] = [{"key": "fm", "a": "freight", "b": "metres", "relation": "leads"}]
    return context(sp, points("freight", "week", W, a) + points("metres", "week", W, b))


def test_version_2_reads_week_to_week_changes_seeded():
    lead = 100 + np.cumsum(noise(4, 80, 10))
    follow = np.roll(lead, 4) + noise(5, 80, 2)
    (r,), _ = lead_lag(_ctx(lead, follow))
    assert LEADLAG_VERSION == "2" and r.version == "2"
    assert r.slots["lag_weeks"] == 4 and float(r.p_value) <= float(LEADS_P)
    assert r.params["reads"] == "week-to-week changes"
    assert r.params["permutations"] == PERMUTATIONS and r.params["night_p"] == str(LEADS_P)
    # 60 changes read from the last 61 weeks
    assert r.window == (W[-61], W[-1])
    (again,), _ = lead_lag(_ctx(lead, follow))
    assert again.as_json() == r.as_json()  # same inputs, same numbers


def test_unrelated_random_walks_no_longer_lead():
    (r,), _ = lead_lag(_ctx(100 + np.cumsum(noise(6, 80, 10)), 100 + np.cumsum(noise(7, 80, 10))))
    assert float(r.p_value) > float(LEADS_P)


def test_version_1_replays_on_levels():
    lead = 100 + noise(4, 80, 10)
    follow = np.roll(lead, 4) + noise(5, 80, 2)
    ctx = _ctx(lead, follow)
    ctx.versions = {LEADLAG: "1"}
    (old,), _ = lead_lag(ctx)
    assert old.version == "1" and old.slots["lag_weeks"] == 4
    assert old.window == (W[-60], W[-1]) and "reads" not in old.params
    assert set(old.params) == {"max_lag_weeks", "permutations", "seed"}


# --- the night's pools -------------------------------------------------------------------------

RW = (dt.date(2026, 10, 1), dt.date(2026, 10, 31))


def _r(det: str, metric: str, p: str, version: str = "1", money: str | None = "9000000") -> Result:
    return Result(
        detector=det,
        version=version,
        series=[f"{metric}|week||", "x|week||"],
        metric=metric,
        breakdown="",
        breakdown_value=None,
        window=RW,
        statistic="1.0",
        p_value=p,
        effect="0.5",
        strong=True,
        direction="down",
        money=money,
        money_basis="computed",
        family=f"pair:{metric}",
    )


def _night(monkeypatch, rs: list[Result]):
    def make(name: str):
        mine = [r for r in rs if r.detector == name]

        def run(ctx: Any) -> tuple[list[Result], Coverage]:
            return list(mine), Coverage(name, "ran", len(mine), len(mine), "metrics")

        return run

    reg = {
        n: dataclasses.replace(detect.REGISTRY[n], run=make(n))
        for n in ("changepoint", "broken_relationship", LEADLAG)
    }
    monkeypatch.setattr(detect, "REGISTRY", reg)
    doc = spec(**{m: {"name": m, "unit": "inr"} for m in {r.metric for r in rs} | {"x"}})
    return detect.run(context(doc, []))


def test_lead_lag_p_values_are_not_in_the_nights_pool(monkeypatch):
    inside = [_r("changepoint", f"c{i}", "0.5") for i in range(28)]
    inside += [_r("changepoint", "step", "0.0003"), _r("broken_relationship", "fm", "0.0002")]
    leads = [_r(LEADLAG, f"l{i}", "0.5", "2", None) for i in range(4)]
    leads += [_r(LEADLAG, "won", "0.001", "2", None)]
    got = _night(monkeypatch, inside + leads).results
    for r in got:
        if r.detector == LEADLAG:
            assert r.params["tests"] == 5 and r.params["pool"] == LEADLAG
        else:  # broken relationship stays in the night's pool, unchanged
            assert r.params["tests"] == 30 and "pool" not in r.params
    step = next(r for r in got if r.metric == "step")
    assert Decimal(step.q_value) == Decimal("0.0003") * 30 / 2
    won = next(r for r in got if r.metric == "won")
    # judged on its own: q over the 5 lead tests; no money, so Sweep's quiet "Also found"
    assert Decimal(won.q_value) == Decimal("0.005") and won.reason == "below materiality"
    assert detect.Detection(got, []).counts()["tests"] == 35  # Sweep still counts every test


def test_a_lead_must_beat_every_shuffle(monkeypatch):
    got = _night(
        monkeypatch,
        [_r("changepoint", "c", "0.5"), _r(LEADLAG, "won", "0.002", "2", None)],
    ).results
    won = next(r for r in got if r.metric == "won")
    assert Decimal(won.q_value) <= Decimal("0.01") and won.reason == "no signal"


def test_a_version_1_lead_stays_in_the_nights_pool(monkeypatch):
    """A run made by version 1 replays as made: its leads were pooled with every test."""
    rs = [_r("changepoint", f"c{i}", "0.5") for i in range(9)] + [_r(LEADLAG, "won", "0.002")]
    got = _night(monkeypatch, rs).results
    assert all(r.params["tests"] == 10 and "pool" not in r.params for r in got)
