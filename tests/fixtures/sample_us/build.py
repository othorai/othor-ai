# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's full timeline, 1 Jan 2024 – 31 Mar 2027, from one seed (docs/plans/sample-us.md).

Built once per seed for the whole horizon, then cut as of a date (`generate.render`): what the
sources hold on a night is a prefix of the same timeline, so every night agrees with the one
before (the prefix rule, as Indigo's `events.py`). The answer key's patterns (U1–U11), its traps
and its later events (F1–F6) are planted here, each with its dates in one place (`EVENTS`).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from tests.fixtures.sample_us import company as co

D = dt.date
DAY = np.timedelta64(1, "D")

# --- the answer key's dates (docs/plans/sample-us.md) ----------------------------------------
EVENTS = {
    "credit_review_from": D(2026, 3, 1),  # U9: orders over $25,000 need a credit review
    "cr_line_slow": (D(2026, 9, 7), D(2026, 12, 13)),  # U2, recovered by F1 (14 Dec)
    "fresno_carrier": (D(2026, 11, 2), D(2027, 1, 10)),  # U3, back to normal by F3 (11 Jan)
    "freight_up": (D(2026, 10, 5), D(2027, 2, 28)),  # U5, renegotiated by F6 (1 Mar)
    "edi_rejected": (D(2026, 10, 12), D(2026, 10, 16)),  # U10a: Eastbrook's invoices never sent
    "southeast_reset": D(2026, 11, 1),  # U1: Tidewater and Magnolia Hill cut the granola set
    "tidewater_back": D(2027, 2, 1),  # F5
    "pacific_pallets": D(2026, 11, 1),  # U1: Pacific Crest adds trail mix and nut butter pallets
    "route9_silent": D(2026, 10, 26),  # U8a
    "harborview_pause": (D(2026, 10, 15), D(2027, 1, 3)),  # trap: answered pause, back F2
    "lone_prairie_hold": (D(2027, 1, 4), D(2027, 3, 22)),  # F4: payments held in a dispute
    "edi_resent": D(2027, 1, 7),  # F7: Eastbrook's rejected invoices re-sent
    "flash_typo_week_ending": D(2026, 11, 21),  # U10b: Southwest 142.5 for 412.5
}
THANKSGIVING = (D(2024, 11, 28), D(2025, 11, 27), D(2026, 11, 26))
FRESNO_SHUTDOWN = ("07-06", "07-17")  # annual maintenance, then a week to catch up
HOLIDAYS = {
    *THANKSGIVING,
    D(2024, 1, 1), D(2024, 5, 27), D(2024, 7, 4), D(2024, 9, 2), D(2024, 12, 25),
    D(2025, 1, 1), D(2025, 5, 26), D(2025, 7, 4), D(2025, 9, 1), D(2025, 12, 25),
    D(2026, 1, 1), D(2026, 5, 25), D(2026, 7, 3), D(2026, 9, 7), D(2026, 12, 25),
    D(2027, 1, 1),
}  # fmt: skip
# month of year → demand; November carries Thanksgiving stock-up and fewer working days
SEASON = {1: 1.03, 2: 1.0, 3: 1.0, 4: 0.99, 5: 1.0, 6: 1.0, 7: 0.98, 8: 1.0, 9: 1.01,
          10: 1.02, 11: 1.07, 12: 0.99}  # fmt: skip
GROWTH = 0.05  # a year, outside the clubs' ramp
PROMO_LIFT = 0.08  # order rate lift per unit of the promotion index, two weeks later (U6)
PROMO_LEAD_WEEKS = 2
COST_PER_CASE = {"Cedar Rapids": 24.0, "Fresno": 31.5}
COST_SPLIT = {5000: 0.60, 5100: 0.15, 5200: 0.25}  # ingredients, packaging, plant labor
FREIGHT_PER_CASE = {"Cedar Rapids": 1.70, "Fresno": 2.15}
FREIGHT_UP = {"Cedar Rapids": 1.25, "Fresno": 1.5}
# U12 (External Signals A, owner 16 and 18 Dec 2026): Fresno's LTL carrier bills a monthly fuel
# surcharge on its contract base rate (not the expedited rate of U5), set from the Brent crude
# price three months before: FUEL_RATE x (Brent / FUEL_BASE - 1) of the base freight. Booked to
# its own account, GL 6215, so freight (GL 6210) and U5 stay exactly as they were; appended after
# the ledger and the bank, so no other row, id or balance moves. Cedar Rapids' carrier charges a
# flat rate.
FUEL_ACCOUNT = 6215
FUEL_PLANTS = ("Fresno",)
FUEL_RATE = 0.2
FUEL_BASE = 50.0
FUEL_LAG_MONTHS = 3
_BRENT_YEARS = {
    2023: (83.1, 82.7, 78.5, 84.1, 75.7, 74.9, 80.1, 86.2, 94, 91.1, 83.2, 77.9),
    2024: (80.2, 83.8, 85.4, 90.1, 82, 82.6, 85.3, 80.9, 74.3, 75.7, 74.4, 73.8),
    2025: (79.2, 75.2, 72.6, 67.7, 64.2, 71.5, 71, 68.2, 68, 64.7, 63.6, 62.7),
    2026: (66.8, 71.1, 103.7, 120.4, 107.5, 85.4, 83.4, 90.9, 116.8, 125),
}
BRENT = {(y, m + 1): v for y, vs in _BRENT_YEARS.items() for m, v in enumerate(vs)}
TRANSIT = {  # days in transit by plant and region
    "Cedar Rapids": {"Midwest": 1.6, "Northeast": 2.6, "Southeast": 2.7, "Southwest": 2.8,
                     "West": 3.6},
    "Fresno": {"West": 2.6, "Southwest": 3.0, "Midwest": 3.6, "Northeast": 4.6,
               "Southeast": 4.5},
}  # fmt: skip
CREDIT_LIMIT = 25000.0
REGULAR = (
    "Warehouse club",
    "Grocery chain",
    "Mass and drug",
    "Convenience distributor",
    "Foodservice distributor",
)


@dataclass
class Timeline:
    seed: int
    accounts: list[co.Account]
    orders: pd.DataFrame  # one row per order, with its shipment and invoice
    lines: pd.DataFrame  # one row per order line
    credits: pd.DataFrame
    ledger: pd.DataFrame
    bank: pd.DataFrame
    promo_z: pd.Series  # the promotion index by week (Monday)


def _days() -> pd.DatetimeIndex:
    return pd.date_range(co.START, co.END, freq="D")


def _ramp(days: np.ndarray, a: D, b: D, v0: float, v1: float) -> np.ndarray:
    """v0 before a, v1 after b, linear between."""
    t = (days - np.datetime64(a)) / (np.datetime64(b) - np.datetime64(a))
    return v0 + (v1 - v0) * np.clip(t.astype(float), 0, 1)


def _between(days: np.ndarray, a: D, b: D | None = None) -> np.ndarray:
    m = days >= np.datetime64(a)
    if b is not None:
        m &= days <= np.datetime64(b)
    return m


def rate_path(acct: co.Account, days: np.ndarray) -> np.ndarray:
    """The account's order rate multiplier by day: ramps, pauses, losses (the answer key)."""
    r = np.full(len(days), acct.rate)
    e = EVENTS
    if acct.channel == "Warehouse club":
        if acct.code == "C1001":  # Pacific Crest: growing, then pallets from 1 Nov (U1, U7)
            r = r * _ramp(days, D(2026, 1, 1), D(2026, 10, 31), 1.0, 1.9)
            r = np.where(_between(days, e["pacific_pallets"]), acct.rate * 3.3, r)
        else:  # Eastbrook, Lone Prairie: the clubs' growth (U7)
            r = r * _ramp(days, D(2026, 1, 1), D(2026, 10, 31), 1.0, 1.7)
    if acct.code == "C1012":  # Tidewater: granola set cut, back 1 Feb (U1, F5)
        r = np.where(_between(days, e["southeast_reset"], e["tidewater_back"] - dt.timedelta(1)),
                     r * 0.2, r)  # fmt: skip
    if acct.code == "C1013":  # Magnolia Hill: granola set cut (U1)
        r = np.where(_between(days, e["southeast_reset"]), r * 0.35, r)
    if acct.code == "C1011":  # Harborview: paused for a warehouse move (trap, F2)
        r = np.where(_between(days, *e["harborview_pause"]), 0.0, r)
    if acct.code == "C1030":  # Route 9: silent (U8a)
        r = np.where(_between(days, e["route9_silent"]), 0.0, r)
    if acct.code in co.SILENT_SINCE:  # U8b
        r = np.where(_between(days, co.SILENT_SINCE[acct.code]), 0.0, r)
    if acct.code in co.CLOSED:
        r = np.where(_between(days, co.CLOSED[acct.code] + dt.timedelta(1)), 0.0, r)
    r = np.where(days < np.datetime64(acct.created), 0.0, r)
    return r


def _calendar(days: pd.DatetimeIndex) -> np.ndarray:
    """Demand by day: weekdays, holidays, season, growth, Thanksgiving week, quarter ends."""
    d64 = days.to_numpy().astype("datetime64[D]")
    wd = days.day_of_week.to_numpy()
    f = np.where(wd < 5, 1.0, 0.04)
    f = f * np.array([SEASON[m] for m in days.month])
    years = (d64 - np.datetime64(co.START)).astype(int) / 365.25
    f = f * (1 + GROWTH) ** years
    hol = np.isin(d64, np.array(sorted(HOLIDAYS), dtype="datetime64[D]"))
    f = np.where(hol, 0.05, f)
    for tg in THANKSGIVING:  # stock-up the week before, a quiet Friday after (trap T1)
        t = np.datetime64(tg)
        f = np.where((d64 >= t - 10 * DAY) & (d64 <= t - 3 * DAY), f * 1.18, f)
        f = np.where(d64 == t + DAY, f * 0.3, f)
    q_end = days.is_quarter_end
    ends = days[q_end].to_numpy().astype("datetime64[D]")
    for end in ends:  # the quarter-end push: last 5 days (trap T3)
        f = np.where((d64 > end - 5 * DAY) & (d64 <= end), f * 1.1, f)
    return f


def _promo(rng: np.random.Generator, days: pd.DatetimeIndex) -> pd.Series:
    mondays = pd.date_range(co.START - dt.timedelta(days=co.START.weekday()), co.END, freq="W-MON")
    return pd.Series(rng.standard_normal(len(mondays)), index=mondays)


@lru_cache(maxsize=2)
def timeline(seed: int = co.SEED) -> Timeline:
    ss = np.random.SeedSequence(seed)
    r_orders, r_amount, r_lines, r_ship, r_credit, r_pay, r_ledger, r_promo = (
        np.random.default_rng(s) for s in ss.spawn(8)
    )
    accts = co.accounts()
    days = _days()
    d64 = days.to_numpy().astype("datetime64[D]")
    cal = _calendar(days)
    promo = _promo(r_promo, days)
    week = (days - pd.to_timedelta(days.day_of_week, unit="D")).normalize()
    lagged = promo.shift(PROMO_LEAD_WEEKS).reindex(week).fillna(0.0).to_numpy()
    lift = np.clip(1 + PROMO_LIFT * lagged, 0.6, 1.5)

    rows = []
    for a in accts:
        per_week, mean, spread, terms, fresno, taxable = co.CHANNELS[a.channel]
        lam = per_week / 5.0 * rate_path(a, d64) * cal * lift
        if a.channel == "Web store":  # every day, no weekday rhythm
            lam = per_week / 7.0 * np.where(cal > 0.03, 1.0, 1.0) * lift
        lam = np.maximum(lam, 0)
        if a.channel in REGULAR:  # standing replenishment orders: a steady cadence
            cum = np.cumsum(lam) + r_orders.random()
            n = np.diff(np.floor(cum), prepend=np.floor(cum[0] - lam[0])).astype(int)
            skip = r_orders.random(len(n)) < 0.04
            n = np.where(skip & (n > 0), n - 1, n)
        else:
            n = r_orders.poisson(lam)
        idx = np.repeat(np.arange(len(days)), n)
        if not len(idx):
            continue
        amt = a.size * mean * np.exp(spread * r_amount.standard_normal(len(idx)) - spread**2 / 2)
        rows.append(
            pd.DataFrame(
                {
                    "day": d64[idx],
                    "cust": a.code,
                    "channel": a.channel,
                    "region": a.region,
                    "state": a.state,
                    "target": amt,
                    "terms": terms,
                    "fresno_p": fresno,
                    "taxable": taxable,
                }
            )
        )
    o = pd.concat(rows, ignore_index=True).sort_values(["day", "cust"], kind="stable")
    o = o.reset_index(drop=True)
    n = len(o)
    day = o["day"].to_numpy().astype("datetime64[D]")

    # U9: from 1 Mar 2026 orders that would land just over $25,000 are trimmed under it
    trim_ok = (
        o["channel"]
        .isin(
            ["Grocery chain", "Mass and drug", "Convenience distributor", "Foodservice distributor"]
        )
        .to_numpy()
    )
    over = (o["target"].to_numpy() >= CREDIT_LIMIT) & (o["target"].to_numpy() < 29500)
    late = day >= np.datetime64(EVENTS["credit_review_from"])
    u = r_amount.random(n)
    trimmed = trim_ok & over & late & (u < 0.7)
    o.loc[trimmed, "target"] = r_amount.uniform(22600, 24900, int(trimmed.sum()))

    # plant: Pacific Crest's pallets from 1 Nov are mostly Fresno (trail mix, nut butters)
    fp = o["fresno_p"].to_numpy().copy()
    pallets = (o["cust"].to_numpy() == "C1001") & (day >= np.datetime64(EVENTS["pacific_pallets"]))
    fp[pallets] = 0.8
    fresno = r_lines.random(n) < fp
    o["plant"] = np.where(fresno, "Fresno", "Cedar Rapids")

    # lines: 1–4 per order from the plant's items; whole cases at the channel's price
    items = pd.DataFrame(co.ITEMS, columns=["item_code", "description", "line"])
    items["price"] = items["line"].map(lambda x: co.LINES[x][1])
    by_plant = {
        "Cedar Rapids": items[items["item_code"].str.startswith("CR-")].reset_index(drop=True),
        "Fresno": items[items["item_code"].str.startswith("FR-")].reset_index(drop=True),
    }
    discount = o["channel"].map({"Warehouse club": 0.88, "Web store": 1.25}).fillna(0.95)
    k = np.minimum(1 + r_lines.poisson(1.2, n), 4)
    lo = np.repeat(np.arange(n), k)
    w = r_lines.gamma(2.0, 1.0, len(lo))
    w = w / np.bincount(lo, weights=w)[lo]
    plant_l = o["plant"].to_numpy()[lo]
    pick = r_lines.random(len(lo))
    codes, prices = np.empty(len(lo), dtype=object), np.empty(len(lo))
    for p, cat in by_plant.items():
        m = plant_l == p
        j = np.minimum((pick[m] * len(cat)).astype(int), len(cat) - 1)
        codes[m] = cat["item_code"].to_numpy()[j]
        prices[m] = cat["price"].to_numpy()[j]
    unit = np.round(prices * discount.to_numpy()[lo], 2)
    cases = np.maximum(1, np.round(o["target"].to_numpy()[lo] * w / unit)).astype(int)
    lines = pd.DataFrame(
        {"order_i": lo, "item_code": codes, "cases": cases, "unit_price": unit,
         "net": np.round(cases * unit, 2)}
    )  # fmt: skip
    o["amount"] = np.round(np.bincount(lo, weights=lines["net"].to_numpy(), minlength=n), 2)
    o["cases"] = np.bincount(lo, weights=cases, minlength=n).astype(int)

    # shipment: ready in 1–3 working days, promised 5 days after the order
    plant = o["plant"].to_numpy()
    lead = r_ship.choice([1, 2, 2, 3], n)
    ready = day + lead * DAY
    late_p = np.full(n, 0.035)
    slow = (plant == "Cedar Rapids") & _between(ready, *EVENTS["cr_line_slow"])
    late_p[slow] = 0.20  # U2: on-time ~96% → ~81% at Cedar Rapids
    extra = np.where(r_ship.random(n) < late_p, r_ship.choice([3, 4, 5], n), 0)
    hold = np.zeros(n, dtype=int)
    for year in (2024, 2025, 2026):  # Fresno shutdown: orders wait, then a catch-up week
        a = np.datetime64(f"{year}-{FRESNO_SHUTDOWN[0]}")
        b = np.datetime64(f"{year}-{FRESNO_SHUTDOWN[1]}")
        m = (plant == "Fresno") & (ready >= a) & (ready <= b)
        hold = np.where(m, (b - ready).astype(int) + 1 + r_ship.integers(0, 5, n), hold)
    shipped = ready + (extra + hold) * DAY
    wd = (shipped.astype("datetime64[D]").view("int64") - 4) % 7  # Mon = 0
    shipped = shipped + np.where(wd == 5, 2, np.where(wd == 6, 1, 0)) * DAY  # no weekend trucks
    hours = r_ship.uniform(7, 17, n)
    o["ready_at"] = pd.to_datetime(ready) + pd.to_timedelta(r_ship.uniform(6, 12, n), unit="h")
    o["shipped_at"] = pd.to_datetime(shipped) + pd.to_timedelta(hours, unit="h")
    o["promised"] = day + 5 * DAY
    o["ship_day"] = shipped.astype("datetime64[D]")
    base = np.array([co_transit(p, r) for p, r in zip(plant, o["region"], strict=True)])
    sd = np.full(n, 0.35)
    wide = (plant == "Fresno") & _between(o["ship_day"].to_numpy(), *EVENTS["fresno_carrier"])
    sd[wide] = 0.6  # U3: the spread widens, the average holds: the new carrier's days vary
    noise = r_ship.standard_normal(n) * sd
    # each day's loads ride the same trucks: a shared day shock for the new carrier
    days_i = (o["ship_day"].to_numpy().astype("datetime64[D]") - np.datetime64(co.START)).astype(
        int
    )
    shock = r_ship.normal(0.1, 0.95, days_i.max() + 1)
    noise = np.where(wide, noise + shock[days_i], noise)
    transit = np.maximum(base + noise, 0.6)
    o["delivered_at"] = o["shipped_at"] + pd.to_timedelta(transit * 24, unit="h")

    # invoice on the ship day (U10a: Eastbrook's EDI batch of 12–16 Oct was rejected and only
    # re-sent on 7 Jan, F7)
    edi = (o["cust"].to_numpy() == "C1002") & _between(
        o["ship_day"].to_numpy(), *EVENTS["edi_rejected"]
    )
    o["inv_day"] = np.where(edi, np.datetime64(EVENTS["edi_resent"]), o["ship_day"].to_numpy())
    o["invoiced"] = True
    o["edi_resent"] = edi
    o["order_no"] = [f"SO-{d.astype(object).year % 100:02d}{i:06d}" for i, d in enumerate(day, 1)]
    o["invoice_no"] = [f"INV-{i:07d}" for i in range(500001, 500001 + n)]
    rate = np.array([co.SALES_TAX[s] for s in o["state"]])
    o["sales_tax"] = np.where(o["taxable"], np.round(o["amount"] * rate, 2), 0.0)
    terms = o["terms"].to_numpy()
    inv_day = o["inv_day"].to_numpy().astype("datetime64[D]")
    o["due"] = inv_day + terms * DAY
    pay_delay = np.round(r_pay.normal(2.0, 5.0, n)).astype(int)
    slow_payers = o["cust"].isin(["C2005", "C2016", "C2022", "C1033"]).to_numpy()
    pay_delay = np.where(slow_payers, pay_delay + 38, pay_delay)
    pay_delay = np.where(terms == 0, 0, np.maximum(pay_delay, -6))
    paid = o["due"].to_numpy().astype("datetime64[D]") + pay_delay * DAY
    # F4: Lone Prairie holds every payment from 4 Jan until the dispute settles on 22 Mar
    h0, h1 = (np.datetime64(x) for x in EVENTS["lone_prairie_hold"])
    held = (o["cust"].to_numpy() == "C1003") & (paid >= h0) & (paid < h1)
    o["paid"] = np.where(held, h1, paid)
    o["terms"] = terms

    # credit memos: damaged, short shipped, pricing, spoilage
    cm = r_credit.random(n) < 0.055
    ci = np.flatnonzero(cm & ~o["edi_resent"].to_numpy())
    credits = pd.DataFrame(
        {
            "order_i": ci,
            "cm_date": o["inv_day"].to_numpy().astype("datetime64[D]")[ci]
            + r_credit.integers(6, 40, len(ci)) * DAY,
            "amount": np.round(
                o["amount"].to_numpy()[ci] * r_credit.uniform(0.02, 0.1, len(ci)), 2
            ),
            "reason": r_credit.choice(
                ["Damaged in transit", "Short shipped", "Pricing error", "Spoilage"], len(ci)
            ),
        }
    )
    ledger = _ledger(o, promo, r_ledger)
    bank = _bank(o, ledger, r_ledger)
    fuel = _fuel_surcharge(o).astype(ledger.dtypes.to_dict())  # U12, after the bank
    ledger = pd.concat([ledger, fuel], ignore_index=True)
    lines["order_no"] = o["order_no"].to_numpy()[lines["order_i"].to_numpy()]
    return Timeline(seed, accts, o, lines, credits, ledger, bank, promo)


def fuel_share(day: D) -> float:
    """U12: the month's fuel surcharge as a share of the base freight, from Brent three months
    before (the last month on disk holds after the file ends)."""
    i = day.year * 12 + day.month - 1 - FUEL_LAG_MONTHS
    key = min((i // 12, i % 12 + 1), max(BRENT))
    return FUEL_RATE * (BRENT[key] / FUEL_BASE - 1)


def _fuel_surcharge(o: pd.DataFrame) -> pd.DataFrame:
    """U12: Fresno's fuel surcharge by ship day, on the contract base rate. No random draw."""
    sd = o["ship_day"].to_numpy().astype("datetime64[D]")
    g = o.assign(ship_day=sd).groupby(["ship_day", "plant"], sort=True)["cases"].sum()
    out = [
        (
            day,
            FUEL_ACCOUNT,
            round(cases * FREIGHT_PER_CASE[plant] * fuel_share(pd.Timestamp(day).date()), 2),
            None,
            plant,
            "Fuel surcharge",
        )
        for (day, plant), cases in g.items()
        if plant in FUEL_PLANTS and FUEL_RATE
    ]
    return pd.DataFrame(
        out, columns=["entry_date", "account_code", "amount", "cust", "plant", "memo"]
    )


def co_transit(plant: str, region: str) -> float:
    return TRANSIT[plant][region]


def _ledger(o: pd.DataFrame, promo: pd.Series, rng: np.random.Generator) -> pd.DataFrame:
    """Cost of goods and freight by plant and ship day; trade promotion by account and week."""
    out = []
    sd = o["ship_day"].to_numpy().astype("datetime64[D]")
    g = o.assign(ship_day=sd).groupby(["ship_day", "plant"], sort=True)["cases"].sum()
    for (day, plant), cases in g.items():
        cost = cases * COST_PER_CASE[plant] * (1 + rng.normal(0, 0.02))
        for acct, share in COST_SPLIT.items():
            out.append((day, acct, round(cost * share, 2), None, plant, "Cost of goods shipped"))
        rate = FREIGHT_PER_CASE[plant]
        if EVENTS["freight_up"][0] <= pd.Timestamp(day).date() <= EVENTS["freight_up"][1]:
            rate *= FREIGHT_UP[plant]
        freight = cases * rate * (1 + rng.normal(0, 0.03))
        out.append((day, 6210, round(freight, 2), None, plant, "Outbound freight"))
    # trade promotion (U6): a weekly budget on the promotion index, booked on Mondays to the
    # accounts that run promotions, in proportion to their size
    promo_accts = [
        a
        for a in co.accounts()
        if a.channel in ("Warehouse club", "Grocery chain", "Mass and drug")
    ]
    weights = np.array(
        [
            co.CHANNELS[a.channel][0] * co.CHANNELS[a.channel][1] * a.rate * a.size
            for a in promo_accts
        ]
    )
    weights = weights / weights.sum()
    for monday, z in promo.items():
        d = monday.date()
        if d < co.START:
            continue
        budget = 26000.0 * max(0.15, 1 + 0.55 * z) * (1 + GROWTH) ** ((d - co.START).days / 365.25)
        for a, w_ in zip(promo_accts, weights, strict=True):
            if d < a.created:
                continue
            out.append(
                (np.datetime64(d), 4410, round(budget * w_, 2), a.code, None, "Trade promotion")
            )
    led = pd.DataFrame(
        out, columns=["entry_date", "account_code", "amount", "cust", "plant", "memo"]
    )
    return led.sort_values(
        ["entry_date", "account_code", "plant", "cust"], kind="stable", na_position="first"
    ).reset_index(drop=True)


def _bank(o: pd.DataFrame, ledger: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Two accounts: receipts into Operating; costs paid out of it; payroll funded every other
    Friday into Payroll and paid out the same day."""
    paid = o[o["invoiced"]].assign(paid=lambda x: x["paid"].to_numpy().astype("datetime64[D]"))
    gross = paid["amount"] + paid["sales_tax"]
    rec = gross.groupby(paid["paid"]).sum()
    cost = ledger.groupby(ledger["entry_date"].to_numpy().astype("datetime64[D]"))["amount"].sum()
    days = pd.date_range(co.START, co.END, freq="D").to_numpy().astype("datetime64[D]")
    rec = rec.reindex(days, fill_value=0.0).to_numpy()
    cost = cost.reindex(days, fill_value=0.0).to_numpy()
    # overheads and payroll: about a third of receipts, paid on working days
    smooth = pd.Series(rec).rolling(30, min_periods=1).mean().to_numpy()
    overhead = 0.335 * smooth * 7 / 5 * (pd.DatetimeIndex(days).day_of_week < 5)
    flow = rec - cost * 0.995 - overhead + rng.normal(0, 9000, len(days))
    balance = 3_800_000 + np.cumsum(flow)
    payroll = np.where(
        (pd.DatetimeIndex(days).day_of_week == 4) & ((days - days[0]).astype(int) // 7 % 2 == 0),
        410000.0,
        0.0,
    )
    rows = []
    for i, d in enumerate(days):
        rows.append((d, "Operating account", round(float(flow[i]), 2), round(float(balance[i]), 2)))
        rows.append(
            (
                d,
                "Payroll account",
                round(float(payroll[i]), 2),
                round(85000 + float(rng.normal(0, 1500)), 2),
            )
        )
    return pd.DataFrame(rows, columns=["entry_date", "bank", "amount", "balance"])
