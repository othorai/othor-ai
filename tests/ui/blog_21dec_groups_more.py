# SPDX-License-Identifier: Apache-2.0
"""More numbers for the long read "When averages lie" (21 Dec 2026), added 19 Dec when the
owner asked for long reads of 10,000 words: the five-number view, the ageing buckets by count and
by value, the segments' medians, three what-if experiments on the year's domestic invoices, and
the carrying cost of the slow group at an example rate (ours, 10% a year, labelled in the post).
Same invoices as blog_21dec_groups.py (sample generator, as seen on 1 Nov 2026, FY26 domestic
paid invoices); nothing hand-typed. Writes the "more" key of tests/ui/blog_21dec_groups.json.

  .venv/bin/python tests/ui/blog_21dec_groups_more.py
"""

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from tests.fixtures.sample_company.generate import generate

RUN = pd.Timestamp("2026-11-01")
RATE = 0.10  # our example cost of money a year, labelled in the post


def main() -> None:
    c = generate(as_of=dt.date(2026, 11, 4))
    r = c.erp["receivables"].copy()
    for k in ("invoice_date", "due_date", "paid_date"):
        r[k] = pd.to_datetime(r[k])
    cu = c.erp["customers"].set_index("customer_id")[["segment", "currency", "payment_terms_days"]]
    r = r.join(cu, on="customer_id")
    r.loc[r.paid_date > RUN, "paid_date"] = pd.NaT
    r["days"] = (r.paid_date - r.invoice_date).dt.days
    fy = r[(r.invoice_date >= "2025-04-01") & (r.invoice_date <= "2026-03-31")]
    dom = fy[fy.currency == "INR"].dropna(subset=["days"]).copy()
    d = dom.days.to_numpy().astype(float)
    a = dom.amount.to_numpy().astype(float)
    out: dict = {}
    out["n"] = len(d)
    out["terms"] = sorted(int(x) for x in dom.payment_terms_days.unique())
    out["pct"] = {str(p): float(np.percentile(d, p)) for p in (10, 25, 50, 75, 90)}
    out["mean"] = float(d.mean())
    out["value_weighted_mean"] = float((d * a).sum() / a.sum())
    srt = np.sort(d)
    out["trimmed_10"] = float(srt[int(0.1 * len(d)) : int(0.9 * len(d))].mean())
    edges = [(0, 30), (31, 60), (61, 90), (91, 120), (121, 10_000)]
    out["buckets"] = [
        {
            "from": lo,
            "to": hi,
            "count_share": float(((d >= lo) & (d <= hi)).mean()),
            "value_share": float(a[(d >= lo) & (d <= hi)].sum() / a.sum()),
            "value_cr": float(a[(d >= lo) & (d <= hi)].sum() / 1e7),
        }
        for lo, hi in edges
    ]
    out["past_terms_share"] = float((d > dom.payment_terms_days.to_numpy()).mean())
    out["segments"] = {
        k: {"n": len(g), "median": float(g.days.median()), "p90": float(np.percentile(g.days, 90))}
        for k, g in dom.groupby("segment")
    }
    fast, slow = d <= 40, d > 75
    # the cost of carrying the slow group's extra days over the fast group's typical time
    extra_days = float(np.median(d[slow]) - np.median(d[fast]))
    out["carry"] = {
        "slow_value_cr": float(a[slow].sum() / 1e7),
        "extra_days": extra_days,
        "rate": RATE,
        "cost_cr": float(a[slow].sum() * RATE * extra_days / 365 / 1e7),
    }
    # three experiments: what each does to the year's average days to pay
    e1 = d.copy()
    e1[fast] = np.maximum(e1[fast] - 5, 0)  # every fast payer 5 days faster
    e2 = d.copy()
    idx = np.flatnonzero(slow)
    half = idx[: len(idx) // 2]  # half of the slow invoices paid like a typical fast one instead
    e2[half] = np.median(d[fast])
    e3 = d.copy()
    e3[slow] = np.maximum(e3[slow] - 30, 0)  # the slow group 30 days faster, still slow

    def summary(e: np.ndarray) -> dict:
        return {
            "mean": float(e.mean()),
            "median": float(np.median(e)),
            "slow_share": float((e > 75).mean()),
        }

    out["what_if"] = {
        "fast_5_days": summary(e1),
        "half_slow_to_fast": summary(e2),
        "slow_30_days": summary(e3),
        "moved_invoices": len(half),
    }
    p = Path("tests/ui/blog_21dec_groups.json")
    doc = json.loads(p.read_text())
    doc["more"] = out
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
