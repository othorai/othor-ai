# SPDX-License-Identifier: Apache-2.0
"""Numbers for the long read "When averages lie" (21 Dec 2026, 13:00 IST; the GTM session's
long read
#14, its sim.py, 18 Dec 2026), version 1 of the two-groups check. Run from a checkout at origin/main
(4401f2b2, 0.60.0, gives the GTM session's sim.json byte for byte); its output is the "v1" half of
tests/ui/blog_21dec_groups.json:

  .venv/bin/python tests/ui/blog_21dec_groups.py > v1.json

Uses only the product's own code: the sample company generator (tests/fixtures/sample_company,
seed 20261101) and the bimodal-average check's two tests (othor/engine/detectors/dip.py, mixture.py,
distributions.thin). Nothing hand-typed. The days-to-pay distribution is NOT one of the sample's
configured metrics (its Business Model points the check at order values only): these are the
check's tests run by hand on another per-event number of the same invented company.
"""

import datetime as dt
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from othor.engine.detectors import dip, mixture
from othor.engine.detectors.distributions import thin
from tests.fixtures.sample_company.generate import generate

SEED = 20261218
RUN = pd.Timestamp("2026-11-01")


def receivables(as_of):
    c = generate(as_of=as_of)
    r = c.erp["receivables"].copy()
    for k in ("invoice_date", "due_date", "paid_date"):
        r[k] = pd.to_datetime(r[k])
    cu = c.erp["customers"].set_index("customer_id")[
        ["customer_code", "segment", "currency", "payment_terms_days"]
    ]
    return r.join(cu, on="customer_id")


def check(v, seed=SEED, samples=dip.NULL_SAMPLES):
    v = np.asarray(v, float)
    v = v[v > 0]
    lv = thin(np.log(v))
    d, p = dip.p_value(lv, np.random.default_rng(seed), samples)
    ch, _ = mixture.best(lv)
    return dict(
        n=len(v),
        dip=float(d),
        p=float(p),
        k=ch.k,
        weights=[float(w) for w in ch.weights],
        typical=[float(np.exp(m)) for m in ch.means],
    )


out = {}
r = receivables(dt.date(2026, 11, 4))
r.loc[r.paid_date > RUN, "paid_date"] = pd.NaT  # as the leader would see it on 1 Nov 2026
r["days"] = (r.paid_date - r.invoice_date).dt.days
fy = r[(r.invoice_date >= "2025-04-01") & (r.invoice_date <= "2026-03-31")]
dom = fy[fy.currency == "INR"].dropna(subset=["days"])
eur = fy[fy.currency == "EUR"].dropna(subset=["days"])
d = dom.days.to_numpy()
out["fy26"] = dict(
    invoices=len(fy),
    open_on_run=int(fy.days.isna().sum()),
    domestic=len(dom),
    export_eur=len(eur),
    mean=float(d.mean()),
    median=float(np.median(d)),
    fast_share=float((d <= 40).mean()),
    slow_share=float((d > 75).mean()),
    between_41_75=int(((d > 40) & (d <= 75)).sum()),
    fast_mean=float(d[d <= 40].mean()),
    slow_mean=float(d[d > 75].mean()),
    slow_median=float(np.median(d[d > 75])),
    fast_median=float(np.median(d[d <= 40])),
    within2_of_mean=int((np.abs(d - round(d.mean())) <= 2).sum()),
    slow_value_cr=float(dom[dom.days > 75].amount.sum() / 1e7),
    value_cr=float(dom.amount.sum() / 1e7),
    by_segment={
        k: dict(n=len(g), mean=float(g.days.mean()), slow=float((g.days > 75).mean()))
        for k, g in dom.groupby("segment")
    },
    eur_mean=float(eur.days.mean()),
    eur_terms=sorted(int(x) for x in eur.payment_terms_days.unique()),
    hist=np.histogram(d, bins=np.arange(0, 165, 5))[0].tolist(),
    days=[int(x) for x in d],
)
out["check_domestic"] = check(d)
full = mixture.best(np.log(d.astype(float)))[0]
out["mixture_full"] = dict(
    weights=list(full.weights), typical=[float(np.exp(m)) for m in full.means]
)
out["check_eur"] = check(eur.days.to_numpy())
j = np.random.default_rng(1)
out["check_domestic_jitter"] = check(d + j.uniform(-0.5, 0.5, len(d)))
out["check_eur_jitter"] = check(eur.days.to_numpy() + j.uniform(-0.5, 0.5, len(eur)))
pc = (
    dom.groupby(["customer_code", "segment"])
    .agg(n=("days", "size"), slow=("days", lambda s: float((s > 75).mean())))
    .reset_index()
)
pc = pc[pc.n >= 10]
out["customers"] = dict(
    count=len(pc),
    nonkey=int((pc.segment != "key").sum()),
    nonkey_10_40=int(((pc.segment != "key") & (pc.slow >= 0.1) & (pc.slow <= 0.4)).sum()),
    zero=int((pc.slow == 0).sum()),
    median=float(pc.slow.median()),
    rows=pc.to_dict("records"),
)
# quarterly average days to pay by invoice quarter: as seen on 1 Nov 2026 vs the same company run
# forward
fwd = receivables(dt.date(2027, 6, 30))
fwd["days"] = (fwd.paid_date - fwd.invoice_date).dt.days
q = []
for lab, a, b in [
    (
        f"Q{(m - 4) // 3 % 4 + 1} FY{(y + (1 if m >= 4 else 0)) % 100:02d}",
        pd.Timestamp(y, m, 1),
        pd.Timestamp(y, m, 1) + pd.DateOffset(months=3),
    )
    for y, m in [(2025, 4), (2025, 7), (2025, 10), (2026, 1), (2026, 4), (2026, 7)]
]:
    now = r[(r.currency == "INR") & (r.invoice_date >= a) & (r.invoice_date < b)]
    later = fwd[(fwd.currency == "INR") & (fwd.invoice_date >= a) & (fwd.invoice_date < b)]
    q.append(
        dict(
            q=lab,
            invoices=len(now),
            paid_by_run=int(now.days.notna().sum()),
            mean_on_run=float(now.days.mean()),
            slow_paid_by_run=int((now.days > 75).sum()),
            mean_eventual=float(later.days.mean()),
            slow_eventual=int((later.days > 75).sum()),
            unpaid_eventual=int(later.days.isna().sum()),
        )
    )
out["quarters"] = q
# whole-number false alarms: one-hump days (no second group) through the check, as stored vs
# jittered
rng = np.random.default_rng(SEED)
fa = {}
for case in ("whole", "jittered", "continuous"):
    fires = 0
    for t in range(100):
        v = rng.normal(38, 6, 589)
        if case != "continuous":
            v = np.round(v)
        if case == "jittered":
            v = v + rng.uniform(-0.5, 0.5, len(v))
        res = check(v, seed=t, samples=199)
        fires += res["p"] <= 0.01 and res["k"] == 2
    fa[case] = fires
out["false_alarms_per_100"] = dict(
    fa,
    setup=(
        "100 one-hump series each, 589 values, mean 38 days, sd 6; dip p from 199 seeded"
        " uniforms; fires = p <= 0.01 and two groups chosen"
    ),
)
json.dump(out, sys.stdout, indent=1, default=float)
