# SPDX-License-Identifier: Apache-2.0
"""The night's tests, by where each one stopped (the Detailed Sweep report, 0.61.0, owner 20 Dec
2026): every result of the night's detection sorted into one stage by the reason the gate stored
for it (`detect._gate`, read, never worked out again), so the report's funnel and its tables are
the run's own.

A result is a test when it was eligible, has a p-value and sits in a reporting pool (the night's
count, `detect.Detection.counts` "tests", which `figures.tests_run` reads). Every test stops at
exactly one stage, in the gate's order:

  goal (where the year will land) → no signal → too small → didn't hold after testing all
  together → left out by you (a known pattern, a snooze or a mute) → already counted in another
  finding → a finding

so the stages add up to the tests (`check` says so, and the report's test asserts it). Pure: the
same results give the same stages (no model, no clock; rule 4)."""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping
from types import SimpleNamespace
from typing import Any, cast

STAGES = ("goal", "nosig", "small", "nofdr", "left", "same", "found")


def is_test(r: Mapping[str, Any]) -> bool:
    """A test of the night: eligible, with a p-value, in a pool that reports (the sealed count)."""
    from othor.engine import detect

    if not r.get("eligible") or r.get("p_value") is None:
        return False
    probe = SimpleNamespace(detector=r["detector"], version=str(r.get("version") or ""))
    pool = detect.pool_of(cast(Any, probe))
    return bool(pool.report)


def stage_of(r: Mapping[str, Any]) -> str:
    """The stage one test stopped at, from its stored reason (the gate's first)."""
    from othor.engine import detect

    reason = str(r.get("reason") or "")
    if (r.get("slots") or {}).get("kind") == "goal" or reason == detect.GOAL_AT_RISK:
        return "goal"
    if r.get("passed"):
        return "found"
    if reason == "below materiality":
        return "small"
    if reason.startswith("not significant after FDR"):
        return "nofdr"
    if reason.startswith("suppressed") or detect._held(reason):
        return "left"
    if reason.startswith("also seen as"):
        return "same"
    return "nosig"


def split(results: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """{stage: its tests} for every stage, plus "untested": the results that weren't a test (not
    eligible, no p-value, or a pool that doesn't report), in the results' own order."""
    out: dict[str, list[dict[str, Any]]] = {k: [] for k in (*STAGES, "untested")}
    for r in results:
        out[stage_of(r) if is_test(r) else "untested"].append(dict(r))
    return out


def counts(parts: Mapping[str, list[Any]]) -> dict[str, int]:
    """Each step of the funnel from the stages: what was left after each gate."""
    n = {k: len(parts.get(k) or []) for k in (*STAGES, "untested")}
    tests = sum(n[k] for k in STAGES)
    together = tests - n["goal"]
    strong = together - n["nosig"]
    big = strong - n["small"]
    held = big - n["nofdr"]
    kept = held - n["left"]
    return {
        **n,
        "tested": tests,
        "together": together,
        "strong": strong,
        "big": big,
        "held": held,
        "kept": kept,
        "findings": kept - n["same"],
    }


def check(c: Mapping[str, int], tests_run: int | None = None) -> bool:
    """The stages add up: every test stopped at one stage, the steps never grow, and (when given)
    the total is the night's sealed count."""
    steps = [c["tested"], c["together"], c["strong"], c["big"], c["held"], c["kept"], c["findings"]]
    ok = sum(c[k] for k in STAGES) == c["tested"] and c["findings"] == c["found"]
    ok = ok and all(a >= b >= 0 for a, b in itertools.pairwise(steps))
    return ok and (tests_run is None or tests_run == c["tested"])


def weighed(results: Iterable[Mapping[str, Any]], fallback: int) -> int:
    """How many tests the inside pool's q-values weighed together: the count stored with each of
    its tests (`detect.bh`); `fallback` for a run that stored none. A member's report says the
    night's, since their q-values were made over every test."""
    got = [
        int((r.get("params") or {}).get("tests") or 0)
        for r in results
        if "pool" not in (r.get("params") or {})
    ]
    return max(got, default=0) or fallback
