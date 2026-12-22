# SPDX-License-Identifier: Apache-2.0
"""Lamp Software, Inc., the invented US software-and-services sample company
(docs/plans/sample-saas.md): who it is, its plans, segments, regions, teams, people and key
accounts. Every name here is invented; every web address ends in `.example`."""

from __future__ import annotations

import datetime as dt

NAME = "Lamp Software"
LEGAL_NAME = "Lamp Software, Inc."
SLUG = "lampsoftware"
WEBSITE = "lampsoftware.example"
CURRENCY = "USD"
TIMEZONE = "America/New_York"
FISCAL_YEAR_START_MONTH = 1
SEED = 20261222

START = dt.date(2024, 1, 1)  # the billing system's first day
END = dt.date(2027, 3, 31)  # the rolling stream's last day
GOLDEN = dt.date(2026, 12, 1)  # the fixed night of the goldens (data to 30 Nov)

OWNER = {
    "name": "Nadia Brennan",
    "role": "CEO",
    "email": "nadia@lampsoftware.example",
}
PEOPLE = {
    "finance": {"name": "Marcus Ellery", "role": "CFO"},
    "sales": {"name": "Owen Achebe", "role": "VP Sales"},
    "support": {"name": "Rafael Quist", "role": "VP Customer Support"},
    "people": {"name": "Ingrid Solberg", "role": "Head of People"},
}

# plans: list price per seat a month (Enterprise is an annual contract, priced per deal)
PLANS = {"Starter": 29.0, "Team": 59.0, "Enterprise": None}
SEGMENTS = ("SMB", "Mid-market", "Enterprise")
REGIONS = ("North America", "EMEA", "APAC")
COUNTRIES = {
    "North America": (("United States", 0.86), ("Canada", 0.14)),
    "EMEA": (
        ("United Kingdom", 0.34),
        ("Germany", 0.22),
        ("France", 0.12),
        ("Netherlands", 0.12),
        ("Ireland", 0.08),
        ("Sweden", 0.12),
    ),
    "APAC": (
        ("Australia", 0.45),
        ("Singapore", 0.25),
        ("Japan", 0.18),
        ("New Zealand", 0.12),
    ),
}
# share of new accounts by region, per segment
REGION_MIX = {
    "SMB": (0.52, 0.33, 0.15),
    "Mid-market": (0.56, 0.29, 0.15),
    "Enterprise": (0.6, 0.27, 0.13),
}
LEAD_SOURCES = (
    "Paid search",
    "Organic search",
    "Outbound",
    "Webinars",
    "Partner referrals",
    "Events",
)
# the support desks: each plan has its own (docs/plans/sample-saas.md, S4 and S9)
DESKS = {"Starter": "Self-serve desk", "Team": "Team desk", "Enterprise": "Enterprise desk"}
# teams and their size on 1 Jan 2024 and at the golden night (about 210 people); team-level counts
# only, never a person's row
TEAMS = {
    "Sales": ("Sales", 22, 28),
    "Customer success": ("Customer success", 12, 16),
    "Self-serve desk": ("Customer support", 8, 10),
    "Team desk": ("Customer support", 15, 18),
    "Enterprise desk": ("Customer support", 6, 8),
    "Engineering": ("Product and engineering", 60, 76),
    "Product and design": ("Product and engineering", 14, 18),
    "Marketing": ("Marketing", 11, 14),
    "Services": ("Services", 12, 16),
    "Finance and admin": ("General and admin", 10, 12),
}

# The key accounts (the eight largest enterprise contracts, each looked after by name in
# Customer success). The first is the answer key's S5: its seat use falls 45% over eight weeks
# from 5 Oct 2026, its renewal due on 9 Feb 2027 (70 days after the golden night).
# code, name, region, country, seats, price per seat a month, start
KEY_ACCOUNTS = [
    ("A0001", "Halvard Freight Systems", "North America", "United States", 1000, 40.0, dt.date(2022, 2, 9)),
    ("A0002", "Elmstead Health Partners", "North America", "United States", 1150, 38.0, dt.date(2021, 6, 14)),
    ("A0003", "Wrenfield Mutual Insurance", "North America", "Canada", 820, 41.0, dt.date(2022, 9, 1)),
    ("A0004", "Quarry Point Manufacturing", "EMEA", "Germany", 760, 39.0, dt.date(2023, 3, 20)),
    ("A0005", "Ashgrove University System", "North America", "United States", 900, 33.0, dt.date(2021, 11, 2)),
    ("A0006", "Meridale Retail Group", "EMEA", "United Kingdom", 640, 42.0, dt.date(2022, 5, 16)),
    ("A0007", "Pinecrest Energy Cooperative", "APAC", "Australia", 560, 40.0, dt.date(2023, 7, 3)),
    ("A0008", "Stonebridge Media Holdings", "EMEA", "Netherlands", 520, 44.0, dt.date(2022, 12, 5)),
]  # fmt: skip
OTHER_ACCOUNTS = "All other accounts"
QUIET_ACCOUNT = "A0001"
QUIET_RENEWAL = dt.date(2027, 2, 9)

# invented company names for the rest of the accounts
_FIRST = (
    "Amber", "Arbor", "Aspen", "Beacon", "Birch", "Blue Heron", "Bramble", "Brightwater",
    "Canyon", "Cardinal", "Cedarline", "Clearpath", "Cobalt", "Copperleaf", "Crestview",
    "Driftwood", "Eastgate", "Ember", "Evergreen", "Fairhaven", "Fernbrook", "Fieldstone",
    "Foxglove", "Glasswing", "Granite", "Greyhawk", "Harbor", "Hazel", "Highland", "Hollow Oak",
    "Indigo Bay", "Ironwood", "Juniper", "Kestrel", "Lakeview", "Lantern", "Larkfield",
    "Linden", "Lodestar", "Maplewood", "Marigold", "Meadowlark", "Moonstone", "Northbank",
    "Oakhurst", "Orchard", "Osprey", "Palisade", "Pebble Creek", "Pinehurst", "Quill",
    "Redwood", "Ridgeline", "Riverbend", "Rosewood", "Saltmarsh", "Sandpiper", "Silverline",
    "Skylark", "Sparrow", "Stillwater", "Summit", "Sunridge", "Tamarack", "Thistle",
    "Timberline", "Truebridge", "Upland", "Valley Forge", "Westbrook", "Whitepine", "Willowmere",
    "Windward", "Yarrow",
)  # fmt: skip
_SECOND = (
    "Studio", "Partners", "Labs", "Group", "Logistics", "Dental", "Architects", "Analytics",
    "Clinics", "Consulting", "Builders", "Foods", "Legal", "Media", "Outfitters", "Realty",
    "Robotics", "Supply", "Travel", "Ventures", "Wellness", "Workshop", "Agency", "Engineering",
    "Health", "Learning", "Marine", "Printing", "Properties", "Systems",
)  # fmt: skip


def company_name(i: int) -> str:
    """An invented company name, different for every number (a fixed shuffle of the pairs)."""
    pairs = len(_FIRST) * len(_SECOND)
    j = (i * 733) % pairs
    name = f"{_FIRST[j % len(_FIRST)]} {_SECOND[j // len(_FIRST)]}"
    n = i // pairs
    return name if n == 0 else f"{name} {('Co.', 'LLC', 'Inc.', 'Ltd', 'Group')[(n - 1) % 5]}"
