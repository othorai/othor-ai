# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's sources as of a date (docs/plans/sample-us.md).

`generate(as_of=…)` cuts the full timeline (`build.timeline`) to what the sources hold on the
night of `as_of`: everything before that day (the run of a night reads up to the day before).
Every night is a prefix of the same timeline, so earlier nights never change.

Sources:
- MySQL `sunnyoak_erp`: customers, invoices, invoice_lines, items, credit_memos, gl_entries,
  receivables, bank_ledger.
- PostgreSQL `sunnyoak_dw`: schema `dw` (fact_order, fact_shipment, fact_shipment_line,
  fact_invoice, dim_customer, dim_item) and `public` (employee, etl_log).
- Google Sheets "Weekly Flash" (`sheets.py`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us import sheets as sh
from tests.fixtures.sample_us.build import Timeline, timeline

GENERATOR_VERSION = "us-2"
ERP = "sunnyoak_erp"
DW = "sunnyoak_dw"
VOID_EVERY = 331  # one invoice in 331 was voided and re-issued under a new number (trap)

# personal columns: never read (names, emails, phones, home addresses, dates of birth, SSNs)
PERSONAL = {
    f"{ERP}.customers": ["buyer_contact_name", "buyer_email"],
    f"{DW}.dw.dim_customer": ["buyer_email"],
    f"{DW}.public.employee": [
        "first_name",
        "last_name",
        "home_address",
        "date_of_birth",
        "ssn_last4",
        "mobile_phone",
    ],
    f"{sh.FLASH}.Contacts": ["Name", "Email", "Phone"],
}


@dataclass
class UsCompany:
    seed: int
    as_of: dt.date
    erp: dict[str, pd.DataFrame]
    dw: dict[str, dict[str, pd.DataFrame]]
    sheets: dict[str, dict[str, Any]]
    sheets_auth: dict[str, Any]
    sheets_auth_revoked: dict[str, Any]
    notes: list[str] = field(default_factory=list)
    generator_version: str = GENERATOR_VERSION

    def personal_columns(self) -> dict[str, list[str]]:
        return PERSONAL

    def data_hash(self) -> str:
        h = hashlib.sha256()
        for name, df in sorted(self.erp.items()):
            h.update(f"erp.{name}".encode())
            h.update(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes())
        for schema, tables in sorted(self.dw.items()):
            for name, df in sorted(tables.items()):
                h.update(f"dw.{schema}.{name}".encode())
                h.update(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes())
        return h.hexdigest()


def _d64(d: dt.date) -> np.datetime64:
    return np.datetime64(d, "D")


def _person(i: int) -> tuple[str, str]:
    first = ("Avery", "Jordan", "Casey", "Morgan", "Riley", "Quinn", "Hayden", "Parker",
             "Rowan", "Emerson", "Skyler", "Reese", "Logan", "Peyton", "Drew", "Sawyer")  # fmt: skip
    last = ("Halvorsen", "Whitcomb", "Brandt", "Oyelaran", "Castellanos", "Pruett", "Nakagawa",
            "Delacroix", "Ferraro", "Lindgren", "Abernathy", "Kowalczyk", "Thibodeaux")  # fmt: skip
    return first[i % len(first)], last[(i * 7) % len(last)]


def render(
    t: Timeline, as_of: dt.date
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, pd.DataFrame]]]:
    cut = _d64(as_of)
    o = t.orders
    day = o["day"].to_numpy().astype("datetime64[D]")
    ship = o["ship_day"].to_numpy().astype("datetime64[D]")
    placed = day < cut
    shipped = placed & (ship < cut)
    inv = shipped & (o["inv_day"].to_numpy().astype("datetime64[D]") < cut)

    # --- customers ------------------------------------------------------------------------
    rows = []
    for i, a in enumerate(t.accounts):
        if a.created >= as_of:
            continue
        closed = a.code in co.CLOSED and co.CLOSED[a.code] < as_of
        first, last = _person(i)
        _per_week, mean, _spread, terms, _fresno, taxable = co.CHANNELS[a.channel]
        rows.append(
            {
                "customer_id": a.code,
                "customer_name": a.name,
                "channel": a.channel,
                "region": a.region,
                "ship_state": a.state,
                "ein": a.ein,
                "status": "inactive" if closed else "active",
                "created_at": pd.Timestamp(a.created) + pd.Timedelta(hours=9 + i % 8),
                "payment_terms": "Due on receipt" if terms == 0 else f"Net {terms}",
                "resale_cert_no": None if taxable else f"RC-{a.state}-{a.code[1:]}{i % 97:02d}",
                "credit_limit": float(round(mean * a.size * 6, -3)),
                "buyer_contact_name": f"{first} {last}",
                "buyer_email": f"{first.lower()}.{last.lower()}@{a.code.lower()}.example",
            }
        )
    customers = pd.DataFrame(rows)

    # --- invoices (ERP), with the void-and-reissue duplicates ------------------------------
    oi = o[inv].copy()
    oi["i"] = np.flatnonzero(inv)
    invoices = pd.DataFrame(
        {
            "invoice_id": oi["i"].to_numpy() + 100001,
            "invoice_no": oi["invoice_no"].to_numpy(),
            "invoice_date": pd.to_datetime(oi["inv_day"]).dt.date.to_numpy(),
            "customer_id": oi["cust"].to_numpy(),
            "order_ref": oi["order_no"].to_numpy(),
            "net_amount": oi["amount"].to_numpy(),
            "sales_tax": oi["sales_tax"].to_numpy(),
            "gross_amount": np.round(oi["amount"].to_numpy() + oi["sales_tax"].to_numpy(), 2),
            "status": "POSTED",
            "due_date": pd.to_datetime(oi["due"]).dt.date.to_numpy(),
            "ship_state": oi["state"].to_numpy(),
        }
    )
    voids = invoices[(oi["i"].to_numpy() % VOID_EVERY) == 7].copy()
    voids["invoice_id"] = voids["invoice_id"] + 9_000_000
    voids["invoice_no"] = voids["invoice_no"].str.replace("INV-", "INV-V", regex=False)
    voids["status"] = "VOID"
    invoices = pd.concat([invoices, voids], ignore_index=True).sort_values(
        ["invoice_date", "invoice_id"], kind="stable"
    )
    invoices = invoices.reset_index(drop=True)

    li = t.lines[np.isin(t.lines["order_i"].to_numpy(), oi["i"].to_numpy())]
    invoice_lines = pd.DataFrame(
        {
            "line_id": np.arange(len(li)) + 1,
            "invoice_id": li["order_i"].to_numpy() + 100001,
            "item_code": li["item_code"].to_numpy(),
            "cases": li["cases"].to_numpy(),
            "unit_price": li["unit_price"].to_numpy(),
            "net_amount": li["net"].to_numpy(),
        }
    )
    # line ids must not depend on as_of: number by position in the whole timeline
    invoice_lines["line_id"] = li.index.to_numpy() + 1
    items = pd.DataFrame(
        {
            "item_code": [c for c, _, _ in co.ITEMS],
            "description": [d for _, d, _ in co.ITEMS],
            "product_line": [x for _, _, x in co.ITEMS],
            "case_pack": [
                24 if "case of 24" in d else 12 if "case of 12" in d else 6 if "of 6" in d else 4
                for _, d, _ in co.ITEMS
            ],
        }
    )

    cr = t.credits[t.credits["cm_date"].to_numpy().astype("datetime64[D]") < cut]
    credit_memos = pd.DataFrame(
        {
            "memo_id": cr.index.to_numpy() + 70001,
            "memo_date": pd.to_datetime(cr["cm_date"]).dt.date.to_numpy(),
            "customer_id": o["cust"].to_numpy()[cr["order_i"].to_numpy()],
            "invoice_id": cr["order_i"].to_numpy() + 100001,
            "amount": cr["amount"].to_numpy(),
            "reason": cr["reason"].to_numpy(),
        }
    )

    led = t.ledger[t.ledger["entry_date"].to_numpy().astype("datetime64[D]") < cut]
    gl = pd.DataFrame(
        {
            "entry_id": led.index.to_numpy() + 1,
            "entry_date": pd.to_datetime(led["entry_date"]).dt.date.to_numpy(),
            "account_code": led["account_code"].to_numpy().astype(int),
            "amount": led["amount"].to_numpy(),
            "customer_id": led["cust"].to_numpy(),
            "plant": led["plant"].to_numpy(),
            "memo": led["memo"].to_numpy(),
        }
    )

    paid = oi["paid"].to_numpy().astype("datetime64[D]")
    is_paid = paid < cut
    gross = np.round(oi["amount"].to_numpy() + oi["sales_tax"].to_numpy(), 2)
    receivables = pd.DataFrame(
        {
            "invoice_id": oi["i"].to_numpy() + 100001,
            "customer_id": oi["cust"].to_numpy(),
            "invoice_date": pd.to_datetime(oi["inv_day"]).dt.date.to_numpy(),
            "due_date": pd.to_datetime(oi["due"]).dt.date.to_numpy(),
            "amount": gross,
            "paid_amount": np.where(is_paid, gross, 0.0),
            "paid_date": [
                pd.Timestamp(p).date() if ok else None for p, ok in zip(paid, is_paid, strict=True)
            ],
        }
    )

    bk = t.bank[t.bank["entry_date"].to_numpy().astype("datetime64[D]") < cut]
    bank_ledger = pd.DataFrame(
        {
            "entry_id": bk.index.to_numpy() + 1,
            "entry_date": pd.to_datetime(bk["entry_date"]).dt.date.to_numpy(),
            "bank": bk["bank"].to_numpy(),
            "amount": bk["amount"].to_numpy(),
            "balance": bk["balance"].to_numpy(),
        }
    )
    # sales orders as the ERP keeps them, with the credit review flag (U9's limit lives here)
    so = o[placed]
    sales_orders = pd.DataFrame(
        {
            "so_id": np.flatnonzero(placed) + 300001,
            "order_no": so["order_no"].to_numpy(),
            "order_date": pd.to_datetime(so["day"]).dt.date.to_numpy(),
            "customer_id": so["cust"].to_numpy(),
            "amount": so["amount"].to_numpy(),
            "credit_review": np.where(
                (so["amount"].to_numpy() >= 25000)
                & (so["day"].to_numpy() >= np.datetime64("2026-03-01")),
                "Y",
                "N",
            ),
        }
    )
    erp = {
        "sales_orders": sales_orders,
        "customers": customers,
        "invoices": invoices,
        "invoice_lines": invoice_lines,
        "items": items,
        "credit_memos": credit_memos,
        "gl_entries": gl,
        "receivables": receivables,
        "bank_ledger": bank_ledger,
    }

    # --- the warehouse ---------------------------------------------------------------------
    keys = {a.code: 5000 + i for i, a in enumerate(t.accounts)}
    op = o[placed]
    shipped_p = shipped[placed]
    inv_p = inv[placed]
    fact_order = pd.DataFrame(
        {
            "order_no": op["order_no"].to_numpy(),
            "order_date": pd.to_datetime(op["day"]).dt.date.to_numpy(),
            "customer_key": op["cust"].map(keys).to_numpy(),
            "channel": op["channel"].to_numpy(),
            "amount": op["amount"].to_numpy(),
            "status": np.where(shipped_p, "Shipped", "Open"),
            "invoice_no": np.where(inv_p, op["invoice_no"].to_numpy(), None),
        }
    )
    os_ = o[shipped]
    delivered = os_["delivered_at"].to_numpy() < np.datetime64(as_of, "ns")
    fact_shipment = pd.DataFrame(
        {
            "shipment_no": ["SH-" + x[3:] for x in os_["order_no"]],
            "order_no": os_["order_no"].to_numpy(),
            "plant": os_["plant"].to_numpy(),
            "carrier": np.where(
                (os_["plant"].to_numpy() == "Fresno")
                & (os_["ship_day"].to_numpy() >= np.datetime64("2026-11-02"))
                & (os_["ship_day"].to_numpy() <= np.datetime64("2027-01-10")),
                "Valley Line LTL",
                np.where(
                    os_["plant"].to_numpy() == "Fresno",
                    "Sierra Freightways",
                    "Prairie Route Carriers",
                ),
            ),
            "ship_date": pd.to_datetime(os_["ship_day"]).dt.date.to_numpy(),
            "ready_at": os_["ready_at"].to_numpy(),
            "shipped_at": os_["shipped_at"].to_numpy(),
            "promised_date": pd.to_datetime(os_["promised"]).dt.date.to_numpy(),
            "delivered_at": np.where(
                delivered, os_["delivered_at"].to_numpy(), np.datetime64("NaT", "ns")
            ),
            "delivered_date": [
                pd.Timestamp(x).date() if ok else None
                for x, ok in zip(os_["delivered_at"].to_numpy(), delivered, strict=True)
            ],
        }
    )
    fact_shipment["delivered_at"] = pd.to_datetime(fact_shipment["delivered_at"])
    ls = t.lines[np.isin(t.lines["order_i"].to_numpy(), np.flatnonzero(shipped))]
    each = ls["item_code"].str.startswith("FR-NB").to_numpy()
    fact_shipment_line = pd.DataFrame(
        {
            "shipment_line_id": ls.index.to_numpy() + 1,
            "shipment_no": ["SH-" + x[3:] for x in ls["order_no"]],
            "item_code": ls["item_code"].to_numpy(),
            "plant": np.where(ls["item_code"].str.startswith("FR-"), "Fresno", "Cedar Rapids"),
            "ship_date": pd.to_datetime(o["ship_day"].to_numpy()[ls["order_i"].to_numpy()]).date,
            "qty": np.where(each, ls["cases"].to_numpy() * co.CASE_UNITS, ls["cases"].to_numpy()),
            "uom": np.where(each, "EA", "CS"),
        }
    )
    fi = o[inv]
    fact_invoice = pd.DataFrame(
        {
            "invoice_no": fi["invoice_no"].to_numpy(),
            "invoice_date": pd.to_datetime(fi["inv_day"]).dt.date.to_numpy(),
            "customer_key": fi["cust"].map(keys).to_numpy(),
            "amount": fi["amount"].to_numpy(),
        }
    )
    dim_customer = pd.DataFrame(
        {
            "customer_key": [keys[a.code] for a in t.accounts if a.created < as_of],
            "customer_name": [a.name for a in t.accounts if a.created < as_of],
            "channel": [a.channel for a in t.accounts if a.created < as_of],
            "region": [a.region for a in t.accounts if a.created < as_of],
            "buyer_email": customers["buyer_email"].to_numpy(),
        }
    )
    dim_item = items[["item_code", "description", "product_line"]].copy()
    emp = []
    for i in range(140):
        first, last = _person(i * 3 + 1)
        plant = "Cedar Rapids" if i % 5 < 3 else "Fresno"
        emp.append(
            {
                "emp_id": 9001 + i,
                "first_name": first,
                "last_name": last,
                "plant": plant,
                "role": (
                    "Line operator",
                    "Warehouse associate",
                    "Maintenance tech",
                    "QA technician",
                )[i % 4],
                "hire_date": dt.date(2015 + i % 11, 1 + i % 12, 1 + i % 28),
                "home_address": f"{100 + i * 13} {('Elm', 'Oak', 'Birch', 'Walnut')[i % 4]} St",
                "date_of_birth": dt.date(1965 + i % 35, 1 + (i * 5) % 12, 1 + (i * 11) % 28),
                "ssn_last4": f"{(i * 7919) % 10000:04d}",
                "mobile_phone": f"(319) 555-{(i * 53) % 10000:04d}",
            }
        )
    employee = pd.DataFrame(emp)
    runs = pd.date_range(co.START, as_of - dt.timedelta(days=1), freq="D")
    etl_log = pd.DataFrame(
        {
            "run_id": np.arange(len(runs)) + 1,
            "started_at": runs + pd.Timedelta(hours=1, minutes=10),
            "job": "nightly_load",
            "status": "succeeded",
        }
    )
    dw = {
        "dw": {
            "fact_order": fact_order,
            "fact_shipment": fact_shipment,
            "fact_shipment_line": fact_shipment_line,
            "fact_invoice": fact_invoice,
            "dim_customer": dim_customer,
            "dim_item": dim_item,
        },
        "public": {"employee": employee, "etl_log": etl_log},
    }
    return erp, dw


def generate(seed: int = co.SEED, as_of: dt.date = co.GOLDEN) -> UsCompany:
    if not co.START < as_of <= co.END + dt.timedelta(days=1):
        raise ValueError(f"as_of must be within {co.START} – {co.END}")
    t = timeline(seed)
    erp, dw = render(t, as_of)
    return UsCompany(
        seed=seed,
        as_of=as_of,
        erp=erp,
        dw=dw,
        sheets=sh.render(t, as_of),
        sheets_auth=sh.auth(),
        sheets_auth_revoked=sh.auth(),
        notes=[f"{co.NAME}, as of {as_of.isoformat()} (data to the day before)"],
    )
