# SPDX-License-Identifier: Apache-2.0
"""Lamp Software's sources as of a date (docs/plans/sample-saas.md).

`generate(as_of=…)` cuts the full timeline (`build.timeline`) to what the sources hold on the
night of `as_of`: everything before that day (the run of a night reads up to the day before).
Every night is a prefix of the same timeline, so earlier nights never change; only the columns
a later day fills in (an invoice paid, a ticket answered, a lead turned into an opportunity, an
opportunity closed) move.

Sources (the same kinds as Sunny Oak's, so production needs nothing new):
- MySQL `bikeapp_app`, billing and the CRM: accounts, mrr_movements, invoices, payments, leads,
  opportunities.
- PostgreSQL `bikeapp_dw`, the warehouse: schema `product` (dim_account, usage_weekly), `support`
  (tickets) and `finance` (gl_entries, team_counts: counts by team, never a person's row).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from tests.fixtures.sample_saas import company as co
from tests.fixtures.sample_saas.build import EVENTS, Timeline, timeline

GENERATOR_VERSION = "saas-1"
APP = "bikeapp_app"
DW = "bikeapp_dw"

# personal columns: never read (a person's name, email address)
PERSONAL = {
    f"{APP}.accounts": ["billing_contact_name", "billing_email"],
    f"{APP}.leads": ["contact_name", "contact_email"],
    f"{DW}.support.tickets": ["contact_name", "contact_email"],
}


@dataclass
class SaasCompany:
    seed: int
    as_of: dt.date
    app: dict[str, pd.DataFrame]
    dw: dict[str, dict[str, pd.DataFrame]]
    notes: list[str] = field(default_factory=list)
    generator_version: str = GENERATOR_VERSION
    # the shape the shared loaders expect (no Google Sheets in this sample)
    sheets: dict = field(default_factory=dict)

    def personal_columns(self) -> dict[str, list[str]]:
        return PERSONAL

    def data_hash(self) -> str:
        h = hashlib.sha256()
        for name, df in sorted(self.app.items()):
            h.update(f"app.{name}".encode())
            h.update(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes())
        for schema, tables in sorted(self.dw.items()):
            for name, df in sorted(tables.items()):
                h.update(f"dw.{schema}.{name}".encode())
                h.update(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes())
        return h.hexdigest()


_FIRST = ("Avery", "Jordan", "Casey", "Morgan", "Riley", "Quinn", "Hayden", "Parker", "Rowan",
          "Emerson", "Skyler", "Reese", "Logan", "Peyton", "Drew", "Sawyer", "Harper", "Kai")  # fmt: skip
_LAST = ("Halloway", "Whitcombe", "Brandvold", "Oyewole", "Castellane", "Pruitt", "Nakamura",
         "Delacourt", "Ferrante", "Lindqvist", "Abernethy", "Kowalski", "Thibault", "Marchetti",
         "Okonkwo", "Varga", "Sorensen")  # fmt: skip


def _person(i: int) -> tuple[str, str]:
    return _FIRST[i % len(_FIRST)], _LAST[(i * 7) % len(_LAST)]


def _email(i: int, domain: str) -> str:
    first, last = _person(i)
    return f"{first.lower()}.{last.lower()}@{domain}.example"


def _dates(s: pd.Series) -> np.ndarray:
    return pd.to_datetime(s).dt.date.to_numpy()


def render(t: Timeline, as_of: dt.date) -> tuple[dict[str, pd.DataFrame], dict]:
    cut = pd.Timestamp(as_of)

    # --- accounts ------------------------------------------------------------------------
    rows = []
    for i, a in enumerate(t.accounts):
        if a.created >= as_of:
            continue
        gone = a.cancelled is not None and a.cancelled < as_of
        first, last = _person(i)
        rows.append(
            {
                "account_id": a.code,
                "account_name": a.name,
                "segment": a.segment,
                "plan": a.plan,
                "region": a.region,
                "country": a.country,
                "key_account": a.key,
                "status": "cancelled" if gone else "active",
                "created_at": pd.Timestamp(a.created) + pd.Timedelta(hours=9 + i % 9),
                "cancelled_on": a.cancelled if gone else None,
                "billing_contact_name": f"{first} {last}",
                "billing_email": _email(i, a.code.lower()),
            }
        )
    accounts = pd.DataFrame(rows)

    mv = t.movements[t.movements["day"] < as_of]
    mrr_movements = pd.DataFrame(
        {
            "movement_id": mv.index.to_numpy() + 1,
            "movement_date": mv["day"].to_numpy(),
            "account_id": mv["account"].to_numpy(),
            "movement_type": mv["kind"].to_numpy(),
            "mrr_change": mv["mrr"].to_numpy().astype(float),
            "seats_change": mv["seats"].to_numpy().astype(int),
        }
    )

    # --- invoices and payments -------------------------------------------------------------
    inv = t.invoices[t.invoices["day"] < as_of]
    paid = np.array([p is not None and p < as_of for p in inv["paid"]])
    voided = inv["duplicate"].to_numpy() & (as_of > EVENTS["duplicates_voided"])
    invoices = pd.DataFrame(
        {
            "invoice_id": inv["invoice_id"].to_numpy(),
            "invoice_no": inv["invoice_no"].to_numpy(),
            "invoice_date": inv["day"].to_numpy(),
            "account_id": inv["account"].to_numpy(),
            "invoice_type": inv["kind"].to_numpy(),
            "amount": inv["amount"].to_numpy().astype(float),
            "status": np.where(voided, "void", np.where(paid, "paid", "open")),
            "due_date": inv["due"].to_numpy(),
            "paid_date": [p if ok else None for p, ok in zip(inv["paid"], paid, strict=True)],
            "payment_method": inv["method"].to_numpy(),
        }
    )
    pay = t.payments[t.payments["day"] < as_of]
    payments = pd.DataFrame(
        {
            "payment_id": pay["payment_id"].to_numpy(),
            "attempted_on": pay["day"].to_numpy(),
            "invoice_id": pay["invoice_id"].to_numpy(),
            "account_id": pay["account"].to_numpy(),
            "amount": pay["amount"].to_numpy().astype(float),
            "method": pay["method"].to_numpy(),
            "status": np.where(pay["ok"].to_numpy(), "succeeded", "failed"),
            "failure_reason": np.where(pay["ok"].to_numpy(), None, "card_declined"),
        }
    )

    # --- the CRM -------------------------------------------------------------------------
    o = t.opportunities
    o_seen = o[o["created"] < as_of]
    opp_of_lead = dict(
        zip(
            o_seen["lead_id"].dropna().astype(int),
            o_seen.loc[o_seen["lead_id"].notna(), "opportunity_id"],
            strict=True,
        )
    )
    ld = t.leads[t.leads["day"] < as_of]
    at = pd.to_datetime(ld["day"]) + pd.to_timedelta(ld["hour"], unit="h")
    touch = at + pd.to_timedelta(ld["touch_hours"], unit="h")
    touched = (touch < cut).to_numpy()
    opp_ids = [opp_of_lead.get(int(i)) for i in ld["lead_id"]]
    age = (as_of - ld["day"]).apply(lambda x: x.days).to_numpy()
    status = np.where(
        [x is not None for x in opp_ids],
        "Converted",
        np.where(age < 10, "Working", "Disqualified"),
    )
    leads = pd.DataFrame(
        {
            "lead_id": ld["lead_id"].to_numpy(),
            "created_at": at.dt.round("s").to_numpy(),
            "created_date": ld["day"].to_numpy(),
            "lead_source": ld["source"].to_numpy(),
            "segment": ld["segment"].to_numpy(),
            "region": ld["region"].to_numpy(),
            "contact_name": [" ".join(_person(int(i))) for i in ld["lead_id"]],
            "contact_email": [_email(int(i), f"prospect{int(i) % 997}") for i in ld["lead_id"]],
            "first_touch_at": np.where(
                touched, touch.dt.round("s").to_numpy(), np.datetime64("NaT", "ns")
            ),
            "first_touch_hours": np.where(touched, ld["touch_hours"].to_numpy(), np.nan),
            "status": status,
            "opportunity_id": pd.array(opp_ids, dtype="Int64"),
        }
    )
    leads["first_touch_at"] = pd.to_datetime(leads["first_touch_at"])
    closed = (o_seen["close"] < as_of).to_numpy()
    span = (o_seen["close"] - o_seen["created"]).apply(lambda x: max(x.days, 1)).to_numpy()
    done = (as_of - o_seen["created"]).apply(lambda x: x.days).to_numpy() / span
    stage_open = np.where(done < 0.35, "Discovery", np.where(done < 0.7, "Proposal", "Negotiation"))
    won = o_seen["won"].to_numpy().astype(bool)
    stage = np.where(closed, np.where(won, "Closed won", "Closed lost"), stage_open)
    team = o_seen["segment"].map(
        {"SMB": "SMB sales", "Mid-market": "Mid-market sales", "Enterprise": "Enterprise sales"}
    )
    opportunities = pd.DataFrame(
        {
            "opportunity_id": o_seen["opportunity_id"].to_numpy(),
            "opportunity_name": o_seen["opportunity_name"].to_numpy(),
            "created_date": o_seen["created"].to_numpy(),
            "lead_id": pd.array(o_seen["lead_id"].to_numpy(), dtype="Int64"),
            "lead_source": o_seen["source"].to_numpy(),
            "segment": o_seen["segment"].to_numpy(),
            "region": o_seen["region"].to_numpy(),
            "sales_team": team.to_numpy(),
            "opportunity_type": o_seen["kind"].to_numpy(),
            "amount": o_seen["amount"].to_numpy().astype(float),
            "stage": stage,
            "close_date": o_seen["close"].to_numpy(),
            "closed_date": [
                c if ok else None for c, ok in zip(o_seen["close"], closed, strict=True)
            ],
            "account_id": [
                acct if (ok and w) or kind == "Renewal" else None
                for acct, ok, w, kind in zip(
                    o_seen["account"], closed, won, o_seen["kind"], strict=True
                )
            ],
        }
    )
    app = {
        "accounts": accounts,
        "mrr_movements": mrr_movements,
        "invoices": invoices,
        "payments": payments,
        "leads": leads,
        "opportunities": opportunities,
    }

    # --- the warehouse ---------------------------------------------------------------------
    dim_account = accounts[
        ["account_id", "account_name", "segment", "plan", "region", "key_account"]
    ].copy()
    us = t.usage[t.usage["week"] + np.timedelta64(7, "D") <= np.datetime64(as_of)]
    usage_weekly = pd.DataFrame(
        {
            "week_start": pd.to_datetime(us["week"]).dt.date.to_numpy(),
            "account_id": us["account"].to_numpy(),
            "seats_bought": us["bought"].to_numpy().astype(int),
            "seats_used": us["used"].to_numpy().astype(int),
            "active_users": us["active"].to_numpy().astype(int),
        }
    )
    tk = t.tickets[t.tickets["opened_at"] < cut]
    ids = tk.index.to_numpy() + 500001
    replied = (tk["first_reply_at"] < cut).to_numpy()
    solved = (tk["solved_at"] < cut).to_numpy()
    rated = tk["surveyed"].to_numpy() & (tk["survey_at"] < cut).to_numpy()
    nat = np.datetime64("NaT", "ns")
    tickets = pd.DataFrame(
        {
            "ticket_id": ids,
            "opened_at": tk["opened_at"].to_numpy(),
            "opened_date": tk["opened_at"].dt.date.to_numpy(),
            "account_id": tk["account"].to_numpy(),
            "plan": tk["plan"].to_numpy(),
            "team": tk["desk"].to_numpy(),
            "priority": tk["priority"].to_numpy(),
            "first_reply_at": np.where(replied, tk["first_reply_at"].to_numpy(), nat),
            "solved_at": np.where(solved, tk["solved_at"].to_numpy(), nat),
            "solved_date": [
                d if ok else None for d, ok in zip(tk["solved_at"].dt.date, solved, strict=True)
            ],
            "satisfaction": pd.array(
                np.where(rated, tk["score"].to_numpy(), np.nan), dtype="Int64"
            ),
            "surveyed_date": [
                d if ok else None for d, ok in zip(tk["survey_at"].dt.date, rated, strict=True)
            ],
            "contact_name": [" ".join(_person(int(i))) for i in ids],
            "contact_email": [_email(int(i), f"customer{int(i) % 1009}") for i in ids],
        }
    )
    for c in ("first_reply_at", "solved_at"):
        tickets[c] = pd.to_datetime(tickets[c])
    led = t.ledger[t.ledger["day"] < as_of]
    gl_entries = pd.DataFrame(
        {
            "entry_id": led.index.to_numpy() + 1,
            "entry_date": led["day"].to_numpy(),
            "account_code": led["account_code"].to_numpy().astype(int),
            "amount": led["amount"].to_numpy().astype(float),
            "segment": led["segment"].to_numpy(),
            "team": led["team"].to_numpy(),
            "channel": led["channel"].to_numpy(),
            "memo": led["memo"].to_numpy(),
        }
    )
    tc = t.teams[t.teams["week"] < as_of]
    team_counts = pd.DataFrame(
        {
            "week_start": tc["week"].to_numpy(),
            "team": tc["team"].to_numpy(),
            "department": tc["department"].to_numpy(),
            "headcount": tc["headcount"].to_numpy().astype(int),
            "joiners": tc["joiners"].to_numpy().astype(int),
            "leavers": tc["leavers"].to_numpy().astype(int),
            "open_roles": tc["open_roles"].to_numpy().astype(int),
        }
    )
    dw = {
        "product": {"dim_account": dim_account, "usage_weekly": usage_weekly},
        "support": {"tickets": tickets},
        "finance": {"gl_entries": gl_entries, "team_counts": team_counts},
    }
    return app, dw


def generate(seed: int = co.SEED, as_of: dt.date = co.GOLDEN) -> SaasCompany:
    if not co.START < as_of <= co.END + dt.timedelta(days=1):
        raise ValueError(f"as_of must be within {co.START} – {co.END}")
    app, dw = render(timeline(seed), as_of)
    return SaasCompany(
        seed=seed,
        as_of=as_of,
        app=app,
        dw=dw,
        notes=[f"{co.NAME}, as of {as_of.isoformat()} (data to the day before)"],
    )
