# SPDX-License-Identifier: Apache-2.0
"""Long read 21 Dec ("When averages lie"), the "v2" half of tests/ui/blog_21dec_groups.json: the
bimodal check's version 2 (0.61.0 branch) on the sample's FY26 days to pay,
and the honest trend (share of each month's domestic invoices still unpaid at 60 days, as of 1 Nov
2026, only months at least 60 days old). Run from a checkout of r061-small."""

import datetime as dt
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from othor.engine.detectors import dip, mixture
from othor.engine.detectors.distributions import STARTS, spread, thin
from tests.fixtures.sample_company.generate import generate

SEED = 20261218
RUN = pd.Timestamp("2026-11-01")
c = generate(as_of=dt.date(2026, 11, 4))
r = c.erp["receivables"].copy()
for k in ("invoice_date", "paid_date"):
    r[k] = pd.to_datetime(r[k])
cu = c.erp["customers"].set_index("customer_id")[["currency", "segment"]]
r = r.join(cu, on="customer_id")
r.loc[r.paid_date > RUN, "paid_date"] = pd.NaT
r["days"] = (r.paid_date - r.invoice_date).dt.days
fy = r[(r.invoice_date >= "2025-04-01") & (r.invoice_date <= "2026-03-31")]


def v2(v):
    v = np.asarray(v, float)
    v = v[v > 0]
    lv = thin(np.log(spread(v, np.random.default_rng(7))))
    d, p = dip.p_value(lv, np.random.default_rng(SEED), dip.NULL_SAMPLES)
    ch, other = mixture.best(lv, STARTS)
    return dict(
        n=len(v),
        dip=round(float(d), 4),
        p=float(p),
        k=ch.k,
        weights=[round(float(w), 3) for w in ch.weights],
        typical=[round(float(np.exp(m)), 1) for m in ch.means],
        bic=round(float(ch.bic), 1),
        other_bic=round(float(other.bic), 1),
        fires=bool(p < 0.01 and ch.k == 2),
    )


out = {
    "domestic_v2": v2(fy[fy.currency == "INR"].days.dropna()),
    "export_v2": v2(fy[fy.currency == "EUR"].days.dropna()),
}
dom = r[r.currency == "INR"].copy()
dom["m"] = dom.invoice_date.dt.to_period("M")
rows = []
for m, g in dom.groupby("m"):
    age = (RUN - g.invoice_date).dt.days
    old = g[age >= 60]
    if len(old) < len(g) or m < pd.Period("2024-10", "M"):
        continue
    unpaid60 = (old.days.isna() | (old.days > 60)).mean()
    rows.append(
        dict(
            month=str(m),
            invoices=len(g),
            unpaid_at_60=round(float(unpaid60), 3),
            mean_paid=round(float(g.days.mean()), 1),
            median_paid=round(float(g.days.median()), 1),
            paid_share=round(float(g.days.notna().mean()), 3),
        )
    )
out["monthly"] = rows
# the same months, every month to Oct 2026, mean of the paid ones (the flattering view)
flat = []
for m, g in dom.groupby("m"):
    if m < pd.Period("2025-10", "M"):
        continue
    flat.append(
        dict(
            month=str(m),
            invoices=len(g),
            paid=int(g.days.notna().sum()),
            mean_paid=round(float(g.days.mean()), 1) if g.days.notna().any() else None,
        )
    )
out["recent_months"] = flat
print(json.dumps(out, indent=1))
