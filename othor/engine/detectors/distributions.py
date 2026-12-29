# SPDX-License-Identifier: Apache-2.0
"""Detectors on value distributions (docs/04 §3): Bimodal average (11) and Process artefact (9).

Bimodal average: an average metric whose per-event values (orders) sit in two groups. Hartigan's
dip on log values (seeded uniform null), and a two-component mixture chosen by BIC to describe
the groups. Fires when the dip is significant and the mixture prefers two groups. No money:
until a target is set, a split average has no ₹ at stake (below materiality). Version 2 (#426,
#427; 18 Dec 2026): values on a grid (whole days, counts, multiples of ₹5) are spread uniformly
within their unit by a seeded draw before the log, since the dip reads heavy ties as steps and
called one group two (version 1 fired on 55 of 100 one-hump series of whole days); and the mixture
starts from a fixed grid of quantile pairs and keeps the lowest BIC. A night made with version 1
replays with it (`Context.versions`).

Process artefact: mass piled just under an Ontology threshold (`threshold` rule: a limit on an
amount, e.g. the ₹5 L discount approval limit). Counts in equal bins just below and just above the
limit should be about equal for a smooth density; a one-sided binomial test on the share below.
No money until the owner says what an over-limit item costs (below materiality).
"""

from __future__ import annotations

import datetime as dt

import numpy as np
from scipy import stats

from othor.engine.detectors import dip, mixture
from othor.engine.detectors.base import Context, Coverage, Result, Spec, dec, pval, register

MAX_VALUES = 500  # the dip on evenly spaced order statistics (error ≤ 1/MAX_VALUES)
BIMODAL = "bimodal_average"
ARTEFACT = "process_artefact"
VERSION = "1"  # process artefact
BIMODAL_VERSION = "2"
# version 2's mixture starts: the 25th/75th percentiles (version 1's only start) first, then a
# fixed grid of quantile pairs; the lowest BIC wins, the first on a tie
STARTS: tuple[tuple[float, float], ...] = (
    (0.25, 0.75),
    *((lo / 100, hi / 100) for lo in range(5, 50, 5) for hi in range(55, 100, 5)),
)


def _result(ctx: Context, name: str, key: str, metric: str, version: str = VERSION) -> Result:
    return Result(
        detector=name,
        version=version,
        series=[f"{metric}|event||{key}"],
        metric=metric,
        breakdown="",
        breakdown_value=None,
        window=(ctx.run_date - dt.timedelta(days=365), ctx.run_date - dt.timedelta(days=1)),
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="none",
        money=None,
        money_basis="no money at stake until a target is set",
        family=f"{name}:{key}",
    )


def thin(x: np.ndarray) -> np.ndarray:
    x = np.sort(x)
    if len(x) <= MAX_VALUES:
        return x
    idx = np.round(np.linspace(0, len(x) - 1, MAX_VALUES)).astype(int)
    out: np.ndarray = x[idx]
    return out


def spread(v: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Values on a grid (ties, and every value a whole number of steps from the smallest), each
    moved by a uniform draw within half a step either way; other values as they are (#426)."""
    u = np.unique(v)
    if len(u) == len(v) or len(u) < 2:
        return v
    step = float(np.min(np.diff(u)))
    k = (u - u[0]) / step
    if not np.allclose(k, np.round(k), rtol=0, atol=1e-6):
        return v
    half = min(step / 2, float(u[0]) / 2)  # stays above zero, for the log
    out: np.ndarray = v + rng.uniform(-half, half, len(v))
    return out


def bimodal(ctx: Context) -> tuple[list[Result], Coverage]:
    probes = ctx.probes.get("distributions") or []
    if not probes:
        return [], Coverage(BIMODAL, "could_not_run", 0, 0, "metrics", needs="distribution")
    min_values = int(ctx.config(BIMODAL).get("min_values", 100))
    out = []
    for pr in probes:
        version = ctx.version(BIMODAL, BIMODAL_VERSION)
        r = _result(ctx, BIMODAL, pr["key"], pr["metric"], version)
        v = np.array([float(x) for x in pr.get("values", []) if x is not None and float(x) > 0])
        if len(v) < min_values:
            r.eligible, r.reason = False, "insufficient events"
            out.append(r)
            continue
        if version == "1":
            lv = thin(np.log(v))
            d, p = dip.p_value(lv, ctx.rng(r.series[0]))
            chosen, _ = mixture.best(lv)
        else:
            lv = thin(np.log(spread(v, ctx.rng(r.series[0] + "|spread"))))
            d, p = dip.p_value(lv, ctx.rng(r.series[0]))
            chosen, _ = mixture.best(lv, STARTS)
        two = chosen.k == 2
        r.statistic, r.effect = dec(d), dec(d * np.sqrt(len(v)))
        r.p_value = pval(p if two else 1.0)
        r.strong = two and min(chosen.weights) >= 0.1
        r.slots = {
            "values": len(v),
            "mean": dec(float(np.mean(v))),
            "groups": [
                {"weight": dec(w), "typical": dec(float(np.exp(m)))}
                for w, m in zip(chosen.weights, chosen.means, strict=True)
            ]
            if two
            else [],
        }
        r.params = {"null": "uniform", "samples": dip.NULL_SAMPLES, "scale": "log"}
        if version != "1":
            r.params |= {"ties": "spread within their unit", "starts": len(STARTS)}
        if not two:
            r.reason = "one group"
        out.append(r)
    return out, Coverage(BIMODAL, "ran", sum(1 for r in out if r.eligible), len(out), "metrics")


def artefact(ctx: Context) -> tuple[list[Result], Coverage]:
    probes = ctx.probes.get("thresholds") or []
    if not probes:
        return [], Coverage(ARTEFACT, "could_not_run", 0, 0, "thresholds", needs="threshold")
    min_events = int(ctx.config(ARTEFACT).get("min_events", 200))
    out = []
    for pr in probes:
        r = _result(ctx, ARTEFACT, pr["key"], pr.get("metric") or pr["key"])
        below, above, events = int(pr["below"]), int(pr["above"]), int(pr["events"])
        r.series = [f"threshold|{pr['key']}"]
        if events < min_events or below + above == 0:
            r.eligible, r.reason = False, "insufficient events"
            out.append(r)
            continue
        test = stats.binomtest(below, below + above, 0.5, alternative="greater")
        ratio = below / above if above else float("inf")
        r.statistic, r.p_value = (
            dec(ratio if np.isfinite(ratio) else None),
            pval(float(test.pvalue)),
        )
        r.effect = dec(below / (below + above))
        r.strong = ratio >= 2.5
        r.direction = "up"
        r.slots = {
            "limit": pr["limit"],
            "band": pr["band"],
            "below": below,
            "above": above,
            "events": events,
            "label": pr.get("label", ""),
        }
        r.params = {"test": "binomial, one-sided", "band": pr["band"]}
        out.append(r)
    return out, Coverage(ARTEFACT, "ran", sum(1 for r in out if r.eligible), len(out), "thresholds")


register(Spec(BIMODAL, BIMODAL_VERSION, "Bimodal average", bimodal, needs=("distribution",)))
register(Spec(ARTEFACT, VERSION, "Process artefact", artefact, needs=("threshold",)))
