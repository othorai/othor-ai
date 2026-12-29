# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak Snacks, the invented US sample company (docs/plans/sample-us.md): who it is, its
plants, regions, products, people and customer accounts. Every name here is invented."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

NAME = "Sunny Oak Snacks"
SLUG = "sunnyoak"
WEBSITE = "sunnyoaksnacks.example"
CURRENCY = "USD"
TIMEZONE = "America/Chicago"
FISCAL_YEAR_START_MONTH = 1
SEED = 20261201

START = dt.date(2024, 1, 1)  # the ERP's first day
END = dt.date(2027, 3, 31)  # the rolling stream's last day
GOLDEN = dt.date(2026, 12, 1)  # the fixed night of the goldens (data to 30 Nov)

OWNER = {
    "name": "Marisol Keane",
    "role": "CEO",
    "email": "marisol@sunnyoaksnacks.example",
    "google_account": "marisol@sunnyoaksnacks.example",
}
PEOPLE = {
    "finance": {"name": "Grant Okafor", "role": "CFO"},
    "sales": {"name": "Tessa Lindqvist", "role": "VP Sales"},
    "operations": {"name": "Ray Delgado", "role": "VP Operations"},
}

PLANTS = {"CR-": "Cedar Rapids", "FR-": "Fresno"}
PLANT_STATE = {"Cedar Rapids": "IA", "Fresno": "CA"}
REGIONS = ("Northeast", "Southeast", "Midwest", "Southwest", "West")
REGION_STATES = {
    "Northeast": ("NY", "PA", "NJ", "MA", "CT"),
    "Southeast": ("GA", "FL", "NC", "SC", "TN"),
    "Midwest": ("IL", "IA", "MN", "OH", "WI"),
    "Southwest": ("TX", "AZ", "NM", "OK"),
    "West": ("CA", "WA", "OR", "CO", "UT"),
}
# state sales tax on taxable sales (web store, corporate dining): a fixed rate per state
SALES_TAX = {
    "NY": 0.08, "PA": 0.06, "NJ": 0.06625, "MA": 0.0625, "CT": 0.0635,
    "GA": 0.07, "FL": 0.07, "NC": 0.0675, "SC": 0.07, "TN": 0.0955,
    "IL": 0.0825, "IA": 0.07, "MN": 0.07375, "OH": 0.0725, "WI": 0.055,
    "TX": 0.0825, "AZ": 0.084, "NM": 0.0763, "OK": 0.0895,
    "CA": 0.0825, "WA": 0.092, "OR": 0.0, "CO": 0.0777, "UT": 0.0719,
}  # fmt: skip

# product lines by plant; list price per case, units per case
LINES = {
    "Granola": ("CR-", 38.0),
    "Snack bars": ("CR-", 42.0),
    "Nut butters": ("FR-", 54.0),
    "Trail mix": ("FR-", 46.0),
}
ITEMS = [
    ("CR-GR-101", "Honey Oat Granola 12 oz, case of 12", "Granola"),
    ("CR-GR-102", "Maple Pecan Granola 12 oz, case of 12", "Granola"),
    ("CR-GR-103", "Dark Cherry Almond Granola 12 oz, case of 12", "Granola"),
    ("CR-GR-110", "Granola Club Pack 2 lb, case of 6", "Granola"),
    ("CR-BR-201", "Peanut Crunch Bar, case of 24", "Snack bars"),
    ("CR-BR-202", "Blueberry Oat Bar, case of 24", "Snack bars"),
    ("CR-BR-203", "Cocoa Almond Bar, case of 24", "Snack bars"),
    ("FR-NB-301", "Creamy Almond Butter 16 oz, case of 12", "Nut butters"),
    ("FR-NB-302", "Crunchy Peanut Butter 16 oz, case of 12", "Nut butters"),
    ("FR-NB-303", "Cashew Butter 12 oz, case of 12", "Nut butters"),
    ("FR-TM-401", "Orchard Trail Mix 10 oz, case of 12", "Trail mix"),
    ("FR-TM-402", "Campfire Trail Mix 10 oz, case of 12", "Trail mix"),
    ("FR-TM-410", "Trail Mix Club Tub 3 lb, case of 4", "Trail mix"),
]
CASE_UNITS = 12  # Fresno's nut butters are counted in eaches in the warehouse

# channel: (orders a week, mean order $, log spread, payment terms days, Fresno share, taxable)
CHANNELS = {
    "Warehouse club": (3.0, 43000.0, 0.15, 45, 0.55, False),
    "Grocery chain": (3.0, 15000.0, 0.33, 30, 0.40, False),
    "Mass and drug": (2.0, 17000.0, 0.33, 30, 0.40, False),
    "Convenience distributor": (1.2, 13000.0, 0.3, 30, 0.35, False),
    "Foodservice distributor": (1.1, 12500.0, 0.3, 30, 0.45, False),
    "Corporate dining": (0.8, 2600.0, 0.35, 30, 0.35, True),
    "Independent grocer": (0.55, 2100.0, 0.40, 15, 0.40, False),
    "Web store": (6.0, 3400.0, 0.25, 0, 0.45, True),
}


@dataclass(frozen=True)
class Account:
    code: str
    name: str
    channel: str
    region: str
    state: str
    ein: str
    created: dt.date
    rate: float = 1.0  # × the channel's orders a week
    size: float = 1.0  # × the channel's mean order


# The named accounts the answer key is about, then the rest.
KEY_ACCOUNTS = [
    # code, name, channel, region, state, rate, size
    ("C1001", "Pacific Crest Warehouse Club", "Warehouse club", "West", "CA", 1.0, 1.0),
    ("C1002", "Eastbrook Members Club", "Warehouse club", "Northeast", "NJ", 1.0, 1.0),
    ("C1003", "Lone Prairie Club Wholesale", "Warehouse club", "Southwest", "TX", 1.0, 1.0),
    ("C1010", "Brickyard Grocers", "Grocery chain", "Northeast", "PA", 1.4, 1.1),
    ("C1011", "Harborview Grocers", "Grocery chain", "Northeast", "MA", 1.0, 1.0),
    ("C1012", "Tidewater Family Grocers", "Grocery chain", "Southeast", "NC", 1.5, 1.8),
    ("C1013", "Magnolia Hill Grocers", "Grocery chain", "Southeast", "GA", 1.4, 1.6),
    ("C1014", "Lakeshore Provisions", "Grocery chain", "Midwest", "IL", 1.2, 1.0),
    ("C1015", "Prairie Basket Foods", "Grocery chain", "Midwest", "IA", 1.0, 1.0),
    ("C1016", "Canyon Mesa Markets", "Grocery chain", "Southwest", "AZ", 1.0, 1.0),
    ("C1017", "Cascade Commons Grocery", "Grocery chain", "West", "WA", 1.0, 1.0),
    ("C1018", "Bayou Lantern Grocers", "Grocery chain", "Southeast", "FL", 0.9, 0.9),
    ("C1020", "Crossroads Drug & Market", "Mass and drug", "Southeast", "TN", 1.0, 1.0),
    ("C1021", "Hearthway Discount Stores", "Mass and drug", "Midwest", "OH", 1.0, 1.0),
    ("C1022", "Desert Sun Drug", "Mass and drug", "Southwest", "NM", 0.8, 1.0),
    ("C1030", "Route 9 Convenience Supply", "Convenience distributor", "Northeast", "NY", 1.0, 1.0),
    ("C1031", "Heartland C-Store Supply", "Convenience distributor", "Midwest", "MN", 1.0, 1.0),
    ("C1032", "Gulf Coast Corner Supply", "Convenience distributor", "Southeast", "FL", 1.0, 1.0),
    ("C1033", "High Plains Pump & Pantry Supply", "Convenience distributor", "Southwest", "OK", 1.0, 1.0),
    ("C1034", "Evergreen Quickstop Distributors", "Convenience distributor", "West", "OR", 1.0, 1.0),
    ("C1040", "Keystone Campus Dining Supply", "Foodservice distributor", "Northeast", "PA", 1.0, 1.0),
    ("C1041", "Red River Foodservice", "Foodservice distributor", "Southwest", "TX", 1.0, 1.0),
    ("C1042", "Great Lakes Commissary", "Foodservice distributor", "Midwest", "WI", 1.0, 1.0),
    ("C1043", "Summit Foodservice Partners", "Foodservice distributor", "West", "CO", 1.0, 1.0),
    ("C1044", "Piedmont Foodservice Co.", "Foodservice distributor", "Southeast", "SC", 1.0, 1.0),
    ("C1090", "Sunny Oak web store", "Web store", "Midwest", "IA", 1.0, 1.0),
]  # fmt: skip

# a new account with Route 9's EIN, opened 2 Nov 2026 (U8a: "billing moved to another account?")
ROUTE9_TWIN = ("C1035", "Route 9 Distribution LLC", "Convenience distributor", "Northeast", "NY")
ROUTE9_TWIN_OPENED = dt.date(2026, 11, 2)

_TOWNS = (
    "Maple Ford", "Cedar Bluff", "Willow Bend", "Copper Ridge", "Elm Hollow", "Stony Creek",
    "Fox Run", "Pine Hollow", "Briar Glen", "Clearwater Flats", "Red Oak", "Silver Lake",
    "Bramble Hill", "Ash Grove", "Juniper Flats", "Mill Pond", "Sandstone", "Larch Valley",
    "Hickory Point", "Meadow Brook", "Quarry Hill", "Sparrow Creek", "Iron Gate", "Tall Pines",
    "Kettle River", "Prairie View", "Granite Falls", "Thistle Down", "Cottonwood", "Dry Creek",
    "Heron Bay", "Linden Park", "Bluebell", "Rocky Ford", "Sweetwater", "Oak Knoll",
)  # fmt: skip
_KINDS = ("Market", "Grocery", "Food Co-op", "Family Foods", "General Store", "Corner Market")
_DINING = (
    "Northfield Tech Campus Dining", "Riverside Hospital Cafes", "Bellmont University Dining",
    "Harbor Point Corporate Cafes", "Westbrook Office Park Kitchens", "Summit Medical Center Cafe",
)  # fmt: skip

# U8b: independents that stopped ordering in summer 2026 and are still marked active
SILENT_SINCE = {
    "C2003": dt.date(2026, 6, 12),
    "C2008": dt.date(2026, 6, 29),
    "C2014": dt.date(2026, 7, 8),
    "C2019": dt.date(2026, 7, 21),
    "C2025": dt.date(2026, 8, 3),
    "C2030": dt.date(2026, 8, 14),
    "C2033": dt.date(2026, 8, 24),
}
# closed accounts (status inactive): no orders after these dates, not missing
CLOSED = {"C2011": dt.date(2025, 9, 30), "C2027": dt.date(2026, 2, 27)}


def ein(code: str) -> str:
    """An invented employer identification number, stable per account (format NN-NNNNNNN)."""
    n = sum((i + 7) * ord(ch) for i, ch in enumerate(code)) * 7919 % 10_000_000
    prefix = 20 + int(code[1:]) % 70
    return f"{prefix:02d}-{n:07d}"


def accounts() -> list[Account]:
    out: list[Account] = []
    for i, (code, name, channel, region, state, rate, size) in enumerate(KEY_ACCOUNTS):
        created = dt.date(2019 + i % 5, 1 + (i * 5) % 12, 1 + (i * 3) % 27)
        out.append(Account(code, name, channel, region, state, ein(code), created, rate, size))
    code, name, channel, region, state = ROUTE9_TWIN
    out.append(Account(code, name, channel, region, state, ein("C1030"), ROUTE9_TWIN_OPENED))
    for j, dining in enumerate(_DINING):
        region = REGIONS[j % 5]
        state = REGION_STATES[region][j % len(REGION_STATES[region])]
        code = f"C15{j:02d}"
        out.append(
            Account(code, dining, "Corporate dining", region, state, ein(code), dt.date(2022, 3, 1))
        )
    n = 0
    for t, town in enumerate(_TOWNS):
        for k in range(2 if t % 3 else 3):
            region = REGIONS[(t + k) % 5]
            state = REGION_STATES[region][(t * 2 + k) % len(REGION_STATES[region])]
            code = f"C2{n:03d}"
            name = f"{town} {_KINDS[(t + k * 2) % len(_KINDS)]}"
            created = dt.date(2018 + n % 7, 1 + n % 12, 1 + (n * 7) % 28)
            out.append(
                Account(
                    code,
                    name,
                    "Independent grocer",
                    region,
                    state,
                    ein(code),
                    created,
                    rate=0.6 + (n % 5) * 0.2,
                    size=0.8 + (n % 4) * 0.15,
                )
            )
            n += 1
    return out
