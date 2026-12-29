# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's Weekly Flash (Google Sheets stand-in): the CFO's office keeps it by hand,
one row per region for each week ending Saturday, sales in $ thousands, before sales tax, as
the ERP invoiced them, typed in on the Monday after. US conventions throughout: the locale is
en_US, dates are M/D/YYYY, weeks run Sunday to Saturday (the product's weeks run Monday to
Sunday: the one-day offset is Sunday's web-store sales, well inside the 0.5% tolerance).

U10b: for the week ending 11/21/2026, Southwest was typed 142.5 instead of 412.5.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.build import EVENTS

if TYPE_CHECKING:
    from tests.fixtures.sample_us.build import Timeline

FLASH_ID = "sample-us-weekly-flash"
FLASH = "Weekly Flash"
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FIRST_WEEK_ENDING = dt.date(2025, 1, 4)


def auth(revoked: bool = False) -> dict[str, Any]:
    return {
        "account": co.OWNER["google_account"],
        "scopes": SCOPES,
        "granted_at": "2026-09-14T10:20:00-05:00",
        "revoked_at": None,
    }


def us_date(d: dt.date) -> str:
    """Google Sheets' en_US default: M/D/YYYY, no leading zeros."""
    return f"{d.month}/{d.day}/{d.year}"


def _tab(sheet_id: int, title: str, values: list[list[str]], edited: str | None) -> dict[str, Any]:
    cols = max((len(r) for r in values), default=0)
    return {
        "properties": {
            "sheetId": sheet_id,
            "title": title,
            "index": sheet_id,
            "gridProperties": {"rowCount": max(len(values), 1) + 20, "columnCount": max(cols, 1)},
        },
        "merges": [],
        "values": values,
        "x_lastEditedTime": edited,
    }


def weekly_sales(t: Timeline, as_of: dt.date) -> pd.DataFrame:
    """Invoiced sales before tax by week ending Saturday and region, for the weeks typed in by
    `as_of` (a week is typed on the Monday after it ends)."""
    o = t.orders
    day = o["inv_day"].to_numpy().astype("datetime64[D]")
    # week ending Saturday: Sun..Sat
    dow = (day.view("int64") + 4) % 7  # Sun = 0
    ending = day + (6 - dow) * np.timedelta64(1, "D")
    g = (
        pd.DataFrame({"ending": ending, "region": o["region"].to_numpy(), "v": o["amount"]})
        .groupby(["ending", "region"])["v"]
        .sum()
        .reset_index()
    )
    g["ending"] = pd.to_datetime(g["ending"]).dt.date
    typed = g["ending"].map(lambda e: e + dt.timedelta(days=2) < as_of)
    return g[typed & (g["ending"] >= FIRST_WEEK_ENDING)].reset_index(drop=True)


def weekly_flash(t: Timeline, as_of: dt.date) -> dict[str, Any]:
    g = weekly_sales(t, as_of)
    sales = [["Week ending", "Region", "Sales ($K)"]]
    for _, r in g.iterrows():
        k = round(float(r["v"]) / 1000, 1)
        if r["ending"] == EVENTS["flash_typo_week_ending"] and r["region"] == "Southwest":
            k = float(str(f"{k:.1f}")[1] + str(f"{k:.1f}")[0] + f"{k:.1f}"[2:])  # 412.5 → 142.5
        sales.append([us_date(r["ending"]), str(r["region"]), f"{k:,.1f}"])
    last = g["ending"].max() if len(g) else FIRST_WEEK_ENDING
    edited = f"{last + dt.timedelta(days=2):%Y-%m-%d}T09:40:00-06:00"
    notes = [
        ["Sales are invoiced sales before sales tax, from the ERP's weekly sales report."],
        ["Weeks run Sunday through Saturday; typed in Monday morning."],
        ["Harborview Grocers paused orders for their DC move, back after New Year's."],
        ["Fresno nut butters are counted in eaches in the warehouse system (12 to a case)."],
    ]
    contacts = [
        ["Name", "Account", "Email", "Phone"],
        ["Dale Pruitt", "Pacific Crest Warehouse Club", "dpruitt@pacificcrest.example", "(559) 555-0142"],
        ["Renee Castillo", "Eastbrook Members Club", "rcastillo@eastbrook.example", "(201) 555-0178"],
        ["Owen Mercer", "Lone Prairie Club Wholesale", "omercer@loneprairie.example", "(512) 555-0119"],
        ["Kara Whitlock", "Tidewater Family Grocers", "kwhitlock@tidewater.example", "(919) 555-0163"],
    ]  # fmt: skip
    return {
        "spreadsheetId": FLASH_ID,
        "properties": {"title": FLASH, "locale": "en_US", "timeZone": co.TIMEZONE},
        "x_drive": {
            "modifiedTime": edited,
            "lastModifyingUser": {"displayName": co.PEOPLE["finance"]["name"]},
        },
        "sheets": [
            _tab(0, "Sales by region", sales, edited),
            _tab(1, "Notes", notes, "2026-11-02T08:15:00-06:00"),
            _tab(2, "Contacts", contacts, "2026-06-30T14:05:00-05:00"),
        ],
    }


def render(t: Timeline, as_of: dt.date) -> dict[str, dict[str, Any]]:
    return {FLASH_ID: weekly_flash(t, as_of)}
