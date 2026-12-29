# SPDX-License-Identifier: Apache-2.0
"""The worked example of docs/adding-a-check.md, tested the way every check is: a planted drop
fires, its clean twin does not, each gate stops what it should, and the answer is the same
bytes however the input arrives."""

from __future__ import annotations

import random

import numpy as np
import pytest

from othor.engine import detect
from othor.ontology.compiler.api import canonical
from tests.detectors import example_drop
from tests.detectors.synth import context, noise, points, spec, weeks

W = weeks(26)
BOOK = {"kind": "snapshot", "unit": "inr", "agg": "sum"}


@pytest.fixture(autouse=True)
def only_the_example(monkeypatch):
    """Sweep with this one check, for this test only: the core's checks stay as they are."""
    monkeypatch.setattr(detect, "REGISTRY", {example_drop.NAME: example_drop.SPEC})


def _world(last=None, seed=1, sd=50_000, n=26):
    """A weekly rupee number near 2 million. With `last`, the final week is planted at that
    value; without it, the final week is as noisy as every other (the clean twin)."""
    values = 2_000_000 + noise(seed, n, sd)
    if last is not None:
        values[-1] = last
    return context(spec(book=BOOK), points("book", "week", weeks(n), values))


def _only(detection):
    (r,) = detection.results
    return r


def test_a_planted_drop_becomes_a_finding():
    r = _only(detect.run(_world(last=1_300_000)))
    assert r.passed and r.reason is None and r.direction == "down"
    assert float(r.p_value) < 1e-6 and r.strong
    assert abs(float(r.money) - 700_000) < 100_000  # the shortfall against the usual level
    assert detect.state(r) == ("assessed", "high")  # strong, and q is under 0.001


def test_the_clean_twin_does_not_fire():
    for seed in range(10):
        r = _only(detect.run(_world(seed=seed)))  # the same noise, no plant
        assert float(r.p_value) > 0.001 and not r.passed, seed


def test_a_short_history_is_not_tested():
    detection = detect.run(_world(last=1_300_000, n=8))
    r = _only(detection)
    assert not r.eligible and r.reason == "insufficient history"
    assert detection.coverage[0].status == "could_not_run"


def test_a_real_but_small_drop_is_below_materiality():
    # a tiny spread makes a 50 000 drop statistically clear, but it is under the 500 000 floor
    r = _only(detect.run(_world(last=1_950_000, sd=5_000)))
    assert float(r.p_value) < 0.01 and not r.passed and r.reason == "below materiality"


def test_a_flat_series_has_no_spread_to_compare_with():
    ctx = context(spec(book=BOOK), points("book", "week", W, np.full(26, 2_000_000.0)))
    r = _only(detect.run(ctx))
    assert not r.eligible and r.reason == "no spread to compare with"


def test_the_answer_does_not_depend_on_the_order_of_the_input():
    values = 2_000_000 + noise(1, 26, 50_000)
    values[-1] = 1_300_000
    pts = points("book", "week", W, values)
    first = detect.run(context(spec(book=BOOK), list(pts)))
    random.Random(7).shuffle(pts)
    second = detect.run(context(spec(book=BOOK), pts))
    as_json = [r.as_json() for r in first.results]
    assert canonical(as_json) == canonical([r.as_json() for r in second.results])
