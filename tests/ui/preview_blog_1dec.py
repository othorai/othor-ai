# SPDX-License-Identifier: Apache-2.0

"""The computed figures for the two posts of 1 Dec 2026, "1 in 100 could be chance" (Signal
analysis, 09:00) and "Regression to the mean" (Signal analysis, 18:00). Dev only, run by hand
(needs `make dev`; the sample sources are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_1dec.py -s -p no:cacheprovider -o addopts=""

1. From the sample company's night of Sun 1 Nov 2026, as the current code runs it: the eleven core
   checks' tests that went into the night's correction, how many had a raw chance under 1 in 100
   (p < 0.01), how many kept a night-wide q of at most 1 in 100 (q <= 0.01), and how many did both.
2. From the sample company's own records (tests/fixtures/sample_company, the generator, seed
   20261101), no app needed:
   - receivables over 60 days as a share of open receivables, the 52 Saturdays to 31 Oct 2026, and
     North's weekly net revenue (clean series C1: nothing planted), each with the largest
     before/after step over every split that leaves 4 weeks a side, and how many of 10,000
     shuffles of the same weeks (seed 20261201) give a step at least as large;
   - every regular customer (invoiced in at least 10 of the 12 months before) in each month from
     Apr 2025 to Mar 2026: that month's net revenue against the customer's own average of the 12
     months before; the top and bottom quarter of each month followed for six months.
Everything goes to tests/ui/blog_1dec.json, read by othor_site/scripts/make_blog_1dec_figures.py."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tests.fixtures.sample_company import measures as m
from tests.fixtures.sample_company.generate import generate
from tests.ui.preview_blog_significant import CORE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "ui" / "blog_1dec.json"
SHUFFLES = 10_000
SEED = 20261201
SIDE = 4  # weeks each side of a split, as the changepoint check asks of a step that has held
FOLLOW = 6  # months a group is followed
REGULAR = 10  # months with an invoice, of the 12 before


def best_step(x: np.ndarray, k: int = SIDE) -> tuple[float, int]:
    """The largest gap between the average before and after a week, over every split."""
    cs = np.cumsum(x)
    n, tot = len(x), cs[-1]
    i = np.arange(k, n - k + 1)
    d = np.abs((tot - cs[i - 1]) / (n - i) - cs[i - 1] / i)
    j = int(d.argmax())
    return float(d[j]), int(i[j])


def shuffled(x: np.ndarray) -> dict[str, Any]:
    step, at = best_step(x)
    rng = np.random.default_rng(SEED)
    steps = np.array([best_step(rng.permutation(x))[0] for _ in range(SHUFFLES)])
    return {
        "step": step,
        "at": at,
        "before": float(x[:at].mean()),
        "after": float(x[at:].mean()),
        "as_large": int((steps >= step).sum()),
        "shuffles": SHUFFLES,
        # the shuffled steps in 30 bins from 0 to the larger of the real step and the largest
        "hist": np.histogram(steps, bins=30, range=(0, max(step, float(steps.max())) * 1.02))[
            0
        ].tolist(),
        "hist_top": max(step, float(steps.max())) * 1.02,
    }


def offline() -> dict[str, Any]:
    c = generate()
    days = pd.date_range(end="2026-10-31", periods=52, freq="W-SAT")
    r60 = m.share_over_60(c, days)
    north = m.clean_series(c, 1)
    north = north[north.index >= days[0]]
    out: dict[str, Any] = {
        "receivables_over_60": {
            "weeks": [d.strftime("%Y-%m-%d") for d in days],
            "values": [round(float(v), 6) for v in r60.values],
            **shuffled(r60.values.astype(float)),
        },
        "north": {
            "weeks": [d.strftime("%Y-%m-%d") for d in north.index],
            "values": [round(float(v), 2) for v in north.values],
            **shuffled(north.values.astype(float)),
        },
    }
    out["receivables_over_60"]["at_week"] = out["receivables_over_60"]["weeks"][
        out["receivables_over_60"]["at"]
    ]
    out["north"]["at_week"] = out["north"]["weeks"][out["north"]["at"]]

    t = m.net_revenue_by_customer_month(c)
    cols = [x for x in t.columns if "2024-04" <= x <= "2026-09"]
    t = t[cols]
    groups = {"top": [], "bottom": [], "all": []}
    seen: set[str] = set()
    starts, sizes, bottom_better, bottom_n, top_lower, top_n = [], [], 0, 0, 0, 0
    for i in range(12, len(cols) - FOLLOW):
        prev = t[cols[i - 12 : i]]
        reg = (prev > 0).sum(axis=1) >= REGULAR
        seen |= set(t.index[reg])
        norm = prev.mean(axis=1)[reg]
        dev = pd.DataFrame({h: t.loc[reg, cols[i + h]] / norm - 1 for h in range(FOLLOW + 1)})
        q = dev[0].quantile([0.25, 0.75])
        top, bot = dev[dev[0] >= q[0.75]], dev[dev[0] <= q[0.25]]
        groups["top"].append(top.mean().values)
        groups["bottom"].append(bot.mean().values)
        groups["all"].append(dev.mean().values)
        starts.append(cols[i])
        sizes.append(len(dev))
        bottom_better += int((bot[1] > bot[0]).sum())
        bottom_n += len(bot)
        top_lower += int((top[1] < top[0]).sum())
        top_n += len(top)
    out["regress"] = {
        "starts": starts,
        "customers_per_month": sizes,
        "customers": len(seen),
        "follow": FOLLOW,
        **{k: [round(float(v), 4) for v in np.mean(g, axis=0)] for k, g in groups.items()},
        "bottom_months": bottom_n,
        "bottom_better_next": bottom_better,
        "top_months": top_n,
        "top_lower_next": top_lower,
    }
    return out


def test_blog_1dec(night) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    _env, _h, _cid, rid, svc = night
    root = Path(svc.settings.data_dir)
    files = sorted(p for p in root.glob("**/detection.json") if str(rid) in str(p)) or sorted(
        root.glob("**/detection.json")
    )
    assert files, "detection.json for the night"
    results = json.loads(files[-1].read_text())
    tested = [
        r
        for r in results
        if r["detector"] in CORE
        and r.get("eligible")
        and r.get("p_value") is not None
        and (r.get("slots") or {}).get("kind") != "goal"
    ]
    p1 = [r for r in tested if float(r["p_value"]) < 0.01]
    q1 = [r for r in tested if r.get("q_value") is not None and float(r["q_value"]) <= 0.01]
    both = [r for r in p1 if r.get("q_value") is not None and float(r["q_value"]) <= 0.01]
    night_counts = {
        "tests": len(tested),
        "p_under_1_in_100": len(p1),
        "q_at_most_1_in_100": len(q1),
        "both": len(both),
        "chance_alone_at_1_in_100": round(len(tested) * 0.01, 2),
        "findings": sum(1 for r in results if r["detector"] in CORE and r.get("passed")),
    }
    out = {"night_1nov": night_counts, **offline()}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "receivables_over_60"}, indent=1)[:3000])
