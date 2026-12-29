# SPDX-License-Identifier: Apache-2.0
"""The sign-up's "Meet Sunny Oak" facts, computed from the fixture (never typed): as
Indigo's "Fabric that leaves the mill on time, every time." / 2 mills · 3 fabric families · 38%
sold abroad · 5 sales regions."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd

from othor.core import fmt
from othor.core.numbers import N
from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.generate import generate

TAGLINE = "Pantry snacks that ship by the case, on time, coast to coast."
LINE = (
    "Sunny Oak Snacks makes granola, snack bars, nut butters and trail mix in Cedar Rapids, "
    "Iowa and Fresno, California, and sells them by the case to grocery chains, warehouse "
    "clubs and distributors across the US."
)


def facts(as_of: dt.date = co.GOLDEN) -> dict[str, Any]:
    c = generate(as_of=as_of)
    inv = c.erp["invoices"]
    inv = inv[inv["status"] == "POSTED"]
    since = as_of - dt.timedelta(days=365)
    last = inv[pd.to_datetime(inv["invoice_date"]) >= pd.Timestamp(since)]
    channel = last["customer_id"].map(c.erp["customers"].set_index("customer_id")["channel"])
    clubs = float(last.loc[channel == "Warehouse club", "net_amount"].sum())
    share = clubs / float(last["net_amount"].sum())
    plants = c.dw["dw"]["fact_shipment"]["plant"].nunique()
    lines = c.erp["items"]["product_line"].nunique()
    regions = c.erp["customers"]["region"].nunique()
    # sales over the last 12 months (owner, 22 Dec 2026: the wait's "$81M in revenue a year")
    with fmt.money_style("USD"):
        sales = N.show(N.money(float(last["net_amount"].sum())), decimals=0)
    return {
        "name": co.NAME,
        "tagline": TAGLINE,
        "line": LINE,
        "figures": [
            f"{plants} plants",
            f"{lines} product lines",
            f"{N.show(N.percent(round(share, 2)))} sold through warehouse clubs",
            f"{regions} sales regions",
        ],
        "sales": sales,
        "as_of": as_of.isoformat(),
    }
