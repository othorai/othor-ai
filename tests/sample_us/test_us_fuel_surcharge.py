# SPDX-License-Identifier: Apache-2.0
"""U12 (External Signals A, owner 16 and 18 Dec 2026): Fresno's carrier bills a monthly fuel
surcharge on its contract base rate, set from the Brent crude price three months before, and
books it to its own account (GL 6215). Freight (GL 6210) and every other figure of the timeline
stay exactly as they were: the surcharge draws no random number and is appended after the ledger
and the bank, so no other row, id or balance moves."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
from scipy import stats

from tests.fixtures.sample_us import build
from tests.fixtures.sample_us import company as co

D = dt.date


def test_the_surcharge_reads_brent_three_months_before() -> None:
    # July 2026 reads April 2026 (120.4 $/bbl): 0.2 × (120.4 ÷ 50 − 1)
    assert build.fuel_share(D(2026, 7, 14)) == 0.2 * (120.4 / 50 - 1)
    # January 2024 reads October 2023 (91.1)
    assert build.fuel_share(D(2024, 1, 2)) == 0.2 * (91.1 / 50 - 1)
    # the plant ends with the last Brent month on disk (October 2026): from February 2027 the
    # surcharge stays where January 2027 left it
    jan = build.fuel_share(D(2027, 1, 20))
    assert jan == 0.2 * (125 / 50 - 1)
    assert build.fuel_share(D(2027, 2, 1)) == jan == build.fuel_share(D(2027, 3, 31))
    assert min(build.fuel_share(D(y, m, 1)) for y in (2024, 2025, 2026) for m in range(1, 13)) > 0


def test_the_plant_adds_its_own_account_and_moves_nothing_else() -> None:
    planted = build.timeline(co.SEED)
    rate, build.FUEL_RATE = build.FUEL_RATE, 0.0
    try:
        plain = build.timeline.__wrapped__(co.SEED)
    finally:
        build.FUEL_RATE = rate
    for name in ("orders", "lines", "credits", "promo_z", "bank"):
        a, b = getattr(planted, name), getattr(plain, name)
        if isinstance(a, pd.Series):
            pd.testing.assert_series_equal(a, b)
        else:
            pd.testing.assert_frame_equal(a, b)
    n = len(plain.ledger)
    pd.testing.assert_frame_equal(planted.ledger.iloc[:n], plain.ledger)  # same rows, same ids
    fuel = planted.ledger.iloc[n:]
    assert (fuel["account_code"] == build.FUEL_ACCOUNT).all() and len(fuel)
    assert set(fuel["plant"]) == {"Fresno"}
    assert (fuel["amount"] > 0).all()


def _monthly_per_case(t: build.Timeline, account: int) -> pd.Series:
    led = t.ledger[t.ledger["account_code"] == account]
    amount = led.groupby(pd.to_datetime(led["entry_date"]).dt.to_period("M"))["amount"].sum()
    o = t.orders
    cases = o.groupby(pd.to_datetime(o["ship_day"]).dt.to_period("M"))["cases"].sum()
    return (amount / cases).dropna()


def test_fuel_surcharge_per_case_follows_brent_three_months_later() -> None:
    fs = _monthly_per_case(build.timeline(co.SEED), build.FUEL_ACCOUNT)
    fs = fs[(fs.index >= pd.Period("2024-01", "M")) & (fs.index <= pd.Period("2026-10", "M"))]
    brent = pd.Series(
        {pd.Period(f"{y}-{m:02d}", "M"): v for (y, m), v in build.BRENT.items()}
    ).sort_index()
    led = brent.shift(3).reindex(fs.index)
    r, _p = stats.spearmanr(fs.pct_change().dropna(), led.pct_change().dropna())
    assert r > 0.6  # Fresno's share of the cases moves it a little month to month
    assert not np.isclose(r, 1.0)
