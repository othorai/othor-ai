# SPDX-License-Identifier: Apache-2.0
"""The sign-up's "Meet Lamp Software" facts, computed from the fixture (never typed), as Sunny
Oak's: its paying accounts, its annual recurring revenue, its regions, its mid-market net revenue
retention, the enterprise share of recurring revenue, and its revenue over the last 12 months."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd

from othor.core import fmt
from othor.core.numbers import N
from tests.fixtures.sample_saas import company as co
from tests.fixtures.sample_saas.generate import SaasCompany, generate

TAGLINE = "Workflow software for growing teams, sold by the seat."
LINE = (
    "Lamp Software sells workflow software by the seat to businesses in North America, "
    "Europe and Asia-Pacific, with onboarding and implementation services, from New York."
)


def mrr_by_account(c: SaasCompany, day: dt.date) -> pd.Series:
    """Each account's monthly recurring revenue on `day` (its MRR movements before it)."""
    mv = c.app["mrr_movements"]
    mrr = mv[mv["movement_date"] < day].groupby("account_id")["mrr_change"].sum()
    return mrr[mrr > 0.005]


def net_retention(c: SaasCompany, segment: str, day: dt.date) -> float:
    """Recurring revenue today from the accounts paying a year before, ÷ theirs then."""
    seg = c.app["accounts"].set_index("account_id")["segment"]
    then = mrr_by_account(c, day - dt.timedelta(days=365))
    then = then[then.index.map(seg) == segment]
    now = mrr_by_account(c, day).reindex(then.index).fillna(0.0)
    return float(now.sum() / then.sum())


def revenue_12_months(c: SaasCompany) -> float:
    """Revenue in the last 12 full months (the ledger's subscription and services revenue)."""
    gl = c.dw["finance"]["gl_entries"]
    end = c.as_of.replace(day=1)
    start = end.replace(year=end.year - 1)
    day = pd.to_datetime(gl["entry_date"])
    keep = gl["account_code"].isin([4000, 4100]) & (day >= pd.Timestamp(start))
    keep &= day < pd.Timestamp(end)
    return float(gl.loc[keep, "amount"].sum())


def facts(as_of: dt.date = co.GOLDEN) -> dict[str, Any]:
    c = generate(as_of=as_of)
    mrr = mrr_by_account(c, as_of)
    seg = c.app["accounts"].set_index("account_id")["segment"]
    enterprise = float(mrr[mrr.index.map(seg) == "Enterprise"].sum() / mrr.sum())
    regions = c.app["accounts"]["region"].nunique()
    nrr = net_retention(c, "Mid-market", as_of)
    with fmt.money_style("USD"):
        arr = N.show(N.money(float(mrr.sum()) * 12), decimals=0)
        sales = N.show(N.money(revenue_12_months(c)), decimals=0)
    return {
        "name": co.NAME,
        "tagline": TAGLINE,
        "line": LINE,
        "figures": [
            f"{N.show(N.count(len(mrr)))} paying accounts",
            f"{arr} recurring revenue a year",
            f"{regions} sales regions",
            f"{N.show(N.percent(round(nrr, 2)))} net retention in mid-market",
        ],
        "accounts": len(mrr),
        "enterprise_share": N.show(N.percent(round(enterprise, 2))),
        "sales": sales,
        "as_of": as_of.isoformat(),
    }
