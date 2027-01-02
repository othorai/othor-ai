# SPDX-License-Identifier: Apache-2.0
"""A member's forecasts (Members 3.0, 0.50; M50.12): the parts members cover, forecast every
night by the same method as the company's numbers (`store.best_series`: the method its own
backtest chose, the calibrated 80% range), with no model, no clock and no I/O.

- **Parts:** each value of a breakdown at least one member covers, of each active number in
  their areas that splits by it, and each single number given at its own places (`adds`). Taken
  from the members' scopes when the night starts and sealed in the run's context
  (`covered_parts`), so replay forecasts the same parts; a night with no member stores none, and
  its context and outputs keep their bytes.
- **Cap:** at most `CAP` series a company (a part forecast at two grains is two), in the parts'
  sorted order, so the night's time stays bounded.
- **Document:** `forecasts_parts.json`, next to `forecasts.json`, keyed
  "metric|grain|breakdown=value": `horizon` (12 periods ahead, as the Forecasts page's), the
  method chosen (`selection`) and why a part says nothing yet (`abstain`).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np

from othor.engine.detectors.base import SeriesIndex
from othor.engine.forecast import abstain as abst
from othor.engine.forecast import store as fstore
from othor.engine.forecast.ets import BAND_WEEKS
from othor.engine.forecast.select import TEST_RULES
from othor.engine.store import Point

CAP = 60  # extra series a company, at most (owner, 5 Dec 2026: plan question 7)
FORMAT = 1


def key(metric: str, grain: str, breakdown: str, value: str) -> str:
    return f"{metric}|{grain}|{breakdown}={value}"


def _active(m: dict[str, Any]) -> bool:
    return bool((m or {}).get("status", "active") == "active")


def parts(spec: dict[str, Any], scopes: list[dict[str, Any] | None]) -> list[dict[str, str]]:
    """The parts the members' scopes cover, sorted, capped at `CAP` series."""
    from othor.briefs.scope import areas_of  # the one reading of a scope's areas (#479)
    from othor.ontology.areas import OTHER

    metrics = spec.get("metrics") or {}
    bds = spec.get("breakdowns") or {}
    got: set[tuple[str, str, str]] = set()
    for sc in scopes:
        if not sc or sc.get("nothing"):
            continue
        only = {str(b): [str(v) for v in vs] for b, vs in (sc.get("only") or {}).items() if vs}
        areas = areas_of(sc)  # None: every area
        for k, m in metrics.items():
            if not _active(m):
                continue
            if areas is not None and ((m or {}).get("area") or OTHER) not in areas:
                continue
            for b in (m or {}).get("breakdowns") or []:
                if b in only and not (bds.get(b) or {}).get("entity"):
                    got |= {(k, b, v) for v in only[b]}
        for a in sc.get("adds") or []:
            k = str((a or {}).get("metric") or "")
            raw = (a or {}).get("only")
            if not _active(metrics.get(k) or {}) or k not in metrics or not isinstance(raw, dict):
                continue
            for b, vs in raw.items():
                if b in ((metrics[k] or {}).get("breakdowns") or []) and isinstance(vs, list):
                    got |= {(k, str(b), str(v)) for v in vs}
    out: list[dict[str, str]] = []
    n = 0
    for k, b, v in sorted(got):
        g = len(fstore.grains(metrics[k]))
        if n + g > CAP:
            break
        n += g
        out.append({"metric": k, "breakdown": b, "value": v})
    return out


def doc(
    spec: dict[str, Any],
    run_date: dt.date,
    outputs: list[Point],
    wanted: list[dict[str, str]],
    test_rules: int = TEST_RULES,
) -> dict[str, Any]:
    """Each covered part forecast PAGE_AHEAD periods at each of its number's grains."""
    del run_date  # the periods come from the points; kept for the step's one signature
    index = SeriesIndex(outputs)
    horizon: dict[str, list[dict[str, Any]]] = {}
    selection: dict[str, Any] = {}
    abstain: dict[str, str] = {}
    for p in wanted:
        metric, b, v = p["metric"], p["breakdown"], p["value"]
        m = (spec.get("metrics") or {}).get(metric) or {}
        weekly = index.get(metric, "week", b, v)
        weeks = 0 if weekly is None else int(np.count_nonzero(~np.isnan(weekly.values)))
        band = weeks >= BAND_WEEKS
        for grain in fstore.grains(m):
            s = index.get(metric, grain, b, v)
            k = key(metric, grain, b, v)
            pairs = (
                []
                if s is None
                else [(d, float(x)) for d, x in zip(s.periods, s.values, strict=True) if x == x]
            )
            if not band:
                abstain[k] = "short_history"
                continue
            periods = [d for d, _ in pairs]
            values = [x for _, x in pairs]
            got, sel = fstore.best_series(
                periods,
                values,
                grain,
                fstore.PAGE_AHEAD,
                mask=fstore._mask(spec, metric, periods, grain),
                band=band,
                flow=m.get("kind", "flow") == "flow",
                test_rules=test_rules,
            )
            if got is None or sel is None:
                abstain[k] = "short_history"
                continue
            f1 = got.points[0]
            why = abst.reason(
                weeks=weeks,
                band_weeks=BAND_WEEKS,
                stale_after_last=False,
                grain=grain,
                p50=float(f1.point),
                lower=None if f1.lower is None else float(f1.lower),
                upper=None if f1.upper is None else float(f1.upper),
            )
            selection[k] = fstore._selection(got, sel)
            if why:
                abstain[k] = why
            horizon[k] = fstore.horizon_rows(got)
    return {
        "format": FORMAT,
        "engine": fstore.ENGINE,
        "parts": list(wanted),
        "horizon": dict(sorted(horizon.items())),
        "selection": dict(sorted(selection.items())),
        "abstain": dict(sorted(abstain.items())),
    }
