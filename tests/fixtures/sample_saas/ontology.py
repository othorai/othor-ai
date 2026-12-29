# SPDX-License-Identifier: Apache-2.0
"""Lamp Software's Business Model, built by hand as Sunny Oak's was
(docs/plans/sample-saas.md).

Monthly recurring revenue (MRR) is the running total of billing's MRR movements (new, expansion,
contraction, churn, price change); annual recurring revenue is MRR × 12. Revenue is what Finance's
ledger earned: subscription revenue (GL 4000) and services (GL 4100). Billings are the invoices
billing sent, void ones left out; the ledger posts each day's billings to GL 1200, and the two are
checked week by week. People counts are by team, never a person.
"""

from __future__ import annotations

from typing import Any

from othor.ontology.service import Change, put
from tests.fixtures.sample_saas import company as co
from tests.fixtures.sample_saas.generate import APP, DW

CONFIRMED = {"confirmed_by": co.OWNER["name"], "confirmed_at": "2026-10-05"}
# the quarter's new-business goal (board deck), the pipeline cover's yardstick
NEW_BUSINESS_QUARTER = "1100000"
PIPELINE_DAYS = 120


def T(source: str, schema: str, table: str) -> dict[str, str]:
    return {"source": source, "schema": schema, "table": table}


def col(name: str, table: str | None = None) -> dict[str, Any]:
    return {"col": name, **({"table": table} if table else {})}


def lit(v: Any) -> dict[str, Any]:
    return {"lit": v}


def op(o: str, *args: Any) -> dict[str, Any]:
    return {"op": o, "args": list(args)}


def m(key: str, missing: str = "not_determinable") -> dict[str, Any]:
    return {"metric": key, "missing": missing}


def share(cond: dict[str, Any]) -> dict[str, Any]:
    """The share of rows where `cond` holds, as an average of 1s and 0s."""
    return {"agg": "avg", "expr": {"case": [[cond, lit(1)]], "else": lit(0)}}


AS_OF = {"param": "as_of"}

AREAS = {
    "arr": "Revenue",
    "mrr": "Revenue",
    "revenue": "Revenue",
    "billings": "Revenue",
    "new_mrr": "Revenue",
    "expansion_mrr": "Revenue",
    "churned_mrr": "Revenue",
    "cancellations": "Customers",
    "paying_accounts": "Customers",
    "seat_use": "Customers",
    "seats_used": "Customers",
    "leads": "Sales",
    "lead_to_opportunity": "Sales",
    "first_touch_hours": "Sales",
    "pipeline_created": "Sales",
    "bookings": "Sales",
    "pipeline_open": "Sales",
    "pipeline_cover": "Sales",
    "collections": "Cash",
    "failed_charge_rate": "Cash",
    "days_to_pay": "Cash",
    "receivables_open": "Cash",
    "tickets": "Support",
    "first_reply_hours": "Support",
    "backlog": "Support",
    "satisfaction": "Support",
    "headcount": "People",
    "leavers": "People",
    "open_roles": "People",
    "marketing_spend": "Costs",
    "payroll": "Costs",
}


def _metric(key: str, **body: Any) -> Change:
    if key in AREAS and body.get("listed", True):
        body = {**body, "area": AREAS[key]}
    return put("metric", key, body, {"from": "Lamp Software Business Model"})


ACCT_BDS = ["segment", "region", "plan"]


def metrics() -> list[Change]:
    mv = T(APP, APP, "mrr_movements")
    inv = T(APP, APP, "invoices")
    pay = T(APP, APP, "payments")
    acc = T(APP, APP, "accounts")
    leads = T(APP, APP, "leads")
    opps = T(APP, APP, "opportunities")
    usage = T(DW, "product", "usage_weekly")
    tix = T(DW, "support", "tickets")
    gl = T(DW, "finance", "gl_entries")
    teams = T(DW, "finance", "team_counts")
    hidden = {"listed": False, "status": "active"}
    movement = lambda kind: op("=", col("movement_type"), lit(kind))  # noqa: E731
    new_business = op("=", col("opportunity_type"), lit("New business"))
    open_as_of = [
        op("<=", col("created_date"), AS_OF),
        op("or", op("is_null", col("closed_date")), op(">", col("closed_date"), AS_OF)),
    ]
    reply_hours = op(
        "*", {"fn": "days_between", "args": [col("first_reply_at"), col("opened_at")]}, lit(24)
    )
    return [
        # --- recurring revenue --------------------------------------------------------------
        _metric(
            "mrr",
            name="Monthly recurring revenue",
            kind="snapshot",
            grain="day",
            description="The running total of billing's MRR movements: new, more or fewer "
            "seats, price changes and cancellations",
            table=mv,
            measure={"agg": "sum", "expr": col("mrr_change")},
            filters=[op("<=", col("movement_date"), AS_OF)],
            breakdowns=[*ACCT_BDS, "key_account"],
            good_when="up",
            **CONFIRMED,
        ),
        _metric(
            "arr",
            name="Annual recurring revenue",
            grain="month",
            description="Monthly recurring revenue × 12",
            formula=op("*", m("mrr"), lit(12)),
            breakdowns=ACCT_BDS,
            headline=True,
            good_when="up",
            **CONFIRMED,
        ),
        _metric(
            "new_mrr",
            name="New MRR",
            family="mrr_moves",
            variant="new",
            grain="month",
            description="Monthly recurring revenue from new accounts",
            table=mv,
            measure={"agg": "sum", "expr": col("mrr_change")},
            date="movement_date",
            filters=[movement("New")],
            breakdowns=ACCT_BDS,
            **CONFIRMED,
        ),
        _metric(
            "expansion_mrr",
            name="Expansion MRR",
            family="mrr_moves",
            variant="expansion",
            grain="month",
            description="Monthly recurring revenue added by accounts buying more seats",
            table=mv,
            measure={"agg": "sum", "expr": col("mrr_change")},
            date="movement_date",
            filters=[movement("Expansion")],
            breakdowns=ACCT_BDS,
            **CONFIRMED,
        ),
        _metric(
            "contraction_mrr",
            name="Contraction MRR",
            family="mrr_moves",
            variant="contraction",
            grain="month",
            table=mv,
            measure={"agg": "sum", "expr": {"fn": "abs", "args": [col("mrr_change")]}},
            date="movement_date",
            filters=[movement("Contraction")],
            breakdowns=ACCT_BDS,
            **hidden,
        ),
        _metric(
            "churned_mrr",
            name="Churned MRR",
            family="mrr_moves",
            variant="churn",
            grain="month",
            description="Monthly recurring revenue lost to cancellations",
            table=mv,
            measure={"agg": "sum", "expr": {"fn": "abs", "args": [col("mrr_change")]}},
            date="movement_date",
            filters=[movement("Churn")],
            breakdowns=ACCT_BDS,
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "cancellations",
            name="Cancellations",
            unit="count",
            grain="week",
            description="Accounts that cancelled",
            table=mv,
            measure={"agg": "count"},
            date="movement_date",
            filters=[movement("Churn")],
            breakdowns=ACCT_BDS,
            at_stake={"metric": "churned_mrr"},
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "paying_accounts",
            name="Paying accounts",
            unit="count",
            kind="snapshot",
            grain="day",
            description="Accounts on a paid plan",
            table=acc,
            measure={"agg": "count"},
            filters=[
                op("<=", col("created_at"), AS_OF),
                op("or", op("is_null", col("cancelled_on")), op(">", col("cancelled_on"), AS_OF)),
            ],
            breakdowns=ACCT_BDS,
            **CONFIRMED,
        ),
        # --- revenue and billings ----------------------------------------------------------
        _metric(
            "revenue",
            name="Revenue",
            grain="month",
            description="Subscription revenue earned (GL 4000) and services (GL 4100)",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("in", col("account_code"), lit(4000), lit(4100))],
            breakdowns=["segment"],
            headline=True,
            **CONFIRMED,
        ),
        _metric(
            "billings",
            name="Billings",
            grain="month",
            description="Invoices sent by billing, subscriptions and services",
            table=inv,
            measure={"agg": "sum", "expr": col("amount")},
            date="invoice_date",
            breakdowns=[*ACCT_BDS, "key_account", "invoice_type", "customer"],
            evidence=["invoice_no", "invoice_date", "amount", "status"],
            **CONFIRMED,
        ),
        _metric(
            "gl_billings",
            name="Billings (ledger)",
            family="billings",
            variant="ledger",
            grain="week",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(1200))],
            **hidden,
        ),
        # --- cash ----------------------------------------------------------------------------
        _metric(
            "collections",
            name="Collections",
            grain="week",
            description="Payments received against invoices",
            table=pay,
            measure={"agg": "sum", "expr": col("amount")},
            date="attempted_on",
            filters=[op("=", col("status"), lit("succeeded"))],
            breakdowns=["segment", "region"],
            headline=True,
            **CONFIRMED,
        ),
        _metric(
            "failed_charge_rate",
            name="Failed card charges",
            unit="percent",
            grain="day",
            description="Share of card charges declined",
            table=pay,
            measure=share(op("=", col("status"), lit("failed"))),
            date="attempted_on",
            filters=[op("=", col("method"), lit("Card"))],
            breakdowns=["region", "segment"],
            at_stake={"metric": "collections"},
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "days_to_pay",
            name="Days to get paid",
            unit="days",
            grain="week",
            description="Days from an invoice to its payment, by the day it was paid",
            table=inv,
            measure={
                "agg": "avg",
                "expr": {"fn": "days_between", "args": [col("paid_date"), col("invoice_date")]},
            },
            date="paid_date",
            filters=[op("not_null", col("paid_date"))],
            breakdowns=["segment", "region"],
            at_stake={"metric": "collections"},
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "receivables_open",
            name="Open receivables",
            kind="snapshot",
            grain="day",
            description="Invoices sent and not yet paid",
            table=inv,
            measure={"agg": "sum", "expr": col("amount")},
            filters=[
                op("<=", col("invoice_date"), AS_OF),
                op("or", op("is_null", col("paid_date")), op(">", col("paid_date"), AS_OF)),
            ],
            breakdowns=["segment", "region"],
            **CONFIRMED,
        ),
        # --- sales: leads, pipeline, bookings ------------------------------------------------
        _metric(
            "leads",
            name="Leads",
            unit="count",
            grain="week",
            description="New leads, by where they came from",
            table=leads,
            measure={"agg": "count"},
            date="created_date",
            breakdowns=["lead_source", "region", "segment"],
            at_stake={"metric": "pipeline_created"},
            **CONFIRMED,
        ),
        _metric(
            "lead_to_opportunity",
            name="Leads that become opportunities",
            unit="percent",
            grain="week",
            description="Share of leads that sales turned into an opportunity, by the week the "
            "lead came in",
            table=leads,
            measure=share(op("not_null", col("opportunity_id"))),
            date="created_date",
            breakdowns=["lead_source", "region", "segment"],
            at_stake={"metric": "pipeline_created"},
            good_when="up",
            **CONFIRMED,
        ),
        _metric(
            "first_touch_hours",
            name="Hours to first touch",
            unit="hours",
            grain="week",
            description="Hours from a lead coming in to sales first reaching out",
            table=leads,
            measure={"agg": "avg", "expr": col("first_touch_hours")},
            date="created_date",
            filters=[op("not_null", col("first_touch_hours"))],
            breakdowns=["lead_source"],
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "pipeline_created",
            name="New pipeline",
            grain="week",
            description="Value of new-business opportunities opened",
            table=opps,
            measure={"agg": "sum", "expr": col("amount")},
            date="created_date",
            filters=[new_business],
            breakdowns=["lead_source", "segment", "region"],
            **CONFIRMED,
        ),
        _metric(
            "bookings",
            name="New business bookings",
            grain="week",
            description="First-year value of new-business deals won",
            table=opps,
            measure={"agg": "sum", "expr": col("amount")},
            date="closed_date",
            filters=[new_business, op("=", col("stage"), lit("Closed won"))],
            breakdowns=["segment", "lead_source", "region"],
            headline=True,
            **CONFIRMED,
        ),
        _metric(
            "pipeline_open",
            name="Open pipeline, next 120 days",
            kind="snapshot",
            grain="day",
            description="New-business opportunities still open that are due to close in the "
            "next 120 days",
            table=opps,
            measure={"agg": "sum", "expr": col("amount")},
            filters=[
                new_business,
                *open_as_of,
                op(
                    "<=",
                    col("close_date"),
                    {"fn": "add_days", "args": [AS_OF, lit(PIPELINE_DAYS)]},
                ),
            ],
            breakdowns=["segment", "lead_source"],
            **CONFIRMED,
        ),
        _metric(
            "pipeline_cover",
            name="Pipeline cover",
            unit="ratio",
            grain="day",
            description="Open pipeline for the next 120 days ÷ the quarter's new-business goal "
            "($1.1 million)",
            formula=op("/", m("pipeline_open"), lit(int(NEW_BUSINESS_QUARTER))),
            good_when="up",
            **CONFIRMED,
        ),
        # --- the product: seats --------------------------------------------------------------
        _metric(
            "seats_bought",
            name="Seats bought",
            unit="count",
            grain="week",
            table=usage,
            measure={"agg": "sum", "expr": col("seats_bought")},
            date="week_start",
            breakdowns=["segment", "key_account"],
            **hidden,
        ),
        _metric(
            "seats_used",
            name="Seats in use",
            unit="count",
            grain="week",
            description="Seats with someone using them that week",
            table=usage,
            measure={"agg": "sum", "expr": col("seats_used")},
            date="week_start",
            breakdowns=["segment", "key_account"],
            **CONFIRMED,
        ),
        _metric(
            "seat_use",
            name="Seat use",
            unit="percent",
            grain="week",
            description="Seats in use ÷ seats bought",
            formula=op("/", m("seats_used"), m("seats_bought")),
            breakdowns=["segment", "key_account"],
            at_stake={"metric": "billings"},
            good_when="up",
            **CONFIRMED,
        ),
        # --- support -------------------------------------------------------------------------
        _metric(
            "tickets",
            name="Support tickets",
            unit="count",
            grain="week",
            description="Tickets opened",
            table=tix,
            measure={"agg": "count"},
            date="opened_date",
            breakdowns=["team", "plan"],
            **CONFIRMED,
        ),
        _metric(
            "first_reply_hours",
            name="Hours to first reply",
            unit="hours",
            grain="week",
            description="Hours from a ticket opening to the desk's first reply",
            table=tix,
            measure={"agg": "avg", "expr": reply_hours},
            date="opened_date",
            filters=[op("not_null", col("first_reply_at"))],
            breakdowns=["team", "plan"],
            at_stake={"metric": "billings"},
            headline=True,
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "backlog",
            name="Open tickets",
            unit="count",
            kind="snapshot",
            grain="day",
            description="Tickets opened and not yet solved",
            table=tix,
            measure={"agg": "count"},
            filters=[
                op("<=", col("opened_date"), AS_OF),
                op("or", op("is_null", col("solved_date")), op(">", col("solved_date"), AS_OF)),
            ],
            breakdowns=["team", "plan"],
            at_stake={"metric": "billings"},
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "satisfaction",
            name="Satisfied customers",
            unit="percent",
            grain="week",
            description="Share of survey answers of 4 or 5 out of 5; the survey goes out two "
            "weeks after a ticket is solved",
            table=tix,
            measure=share(op(">=", col("satisfaction"), lit(4))),
            date="surveyed_date",
            filters=[op("not_null", col("satisfaction"))],
            breakdowns=["team", "plan"],
            at_stake={"metric": "billings"},
            good_when="up",
            **CONFIRMED,
        ),
        # --- people (counts by team, never a person) -----------------------------------------
        _metric(
            "headcount",
            name="Headcount",
            unit="count",
            kind="snapshot",
            grain="day",
            description="People in each team, as at the latest weekly count",
            table=teams,
            measure={"agg": "last", "expr": col("headcount")},
            last_by={"partition": ["team"], "order": ["week_start"]},
            filters=[op("<=", col("week_start"), AS_OF)],
            breakdowns=["team", "department"],
            **CONFIRMED,
        ),
        _metric(
            "open_roles",
            name="Open roles",
            unit="count",
            kind="snapshot",
            grain="day",
            table=teams,
            measure={"agg": "last", "expr": col("open_roles")},
            last_by={"partition": ["team"], "order": ["week_start"]},
            filters=[op("<=", col("week_start"), AS_OF)],
            breakdowns=["team", "department"],
            **CONFIRMED,
        ),
        _metric(
            "leavers",
            name="Leavers",
            unit="count",
            grain="month",
            table=teams,
            measure={"agg": "sum", "expr": col("leavers")},
            date="week_start",
            breakdowns=["team", "department"],
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "joiners",
            name="Joiners",
            unit="count",
            grain="month",
            table=teams,
            measure={"agg": "sum", "expr": col("joiners")},
            date="week_start",
            breakdowns=["team", "department"],
            **hidden,
        ),
        # --- costs ---------------------------------------------------------------------------
        _metric(
            "marketing_spend",
            name="Marketing spend",
            grain="week",
            description="Marketing programs (GL 6100), by channel",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(6100))],
            breakdowns=["channel"],
            **CONFIRMED,
        ),
        _metric(
            "payroll",
            name="Payroll",
            grain="month",
            description="Payroll (GL 6000), by team",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(6000))],
            breakdowns=["team"],
            **CONFIRMED,
        ),
    ]


def rules() -> list[Change]:
    def r(key: str, **body: Any) -> Change:
        return put("rule", key, body, {"from": "Lamp Software Business Model"})

    acc = T(APP, APP, "accounts")
    dim = T(DW, "product", "dim_account")

    def join(key: str, table: dict[str, str], to: dict[str, str]) -> Change:
        return r(key, kind="join", table=table, to=to, on=[("account_id", "account_id")])

    return [
        r(
            "revenue_book_of_record",
            kind="book_of_record",
            concept="revenue",
            source=DW,
            over=[APP],
            text="Revenue is what Finance's ledger earned; billing says what was invoiced",
        ),
        r(
            "void_invoices",
            kind="filter",
            table=T(APP, APP, "invoices"),
            expr=op("<>", col("status"), lit("void")),
            text="Void invoices are left out",
        ),
        join("join_movements_accounts", T(APP, APP, "mrr_movements"), acc),
        join("join_invoices_accounts", T(APP, APP, "invoices"), acc),
        join("join_payments_accounts", T(APP, APP, "payments"), acc),
        join("join_usage_accounts", T(DW, "product", "usage_weekly"), dim),
        join("join_tickets_accounts", T(DW, "support", "tickets"), dim),
    ]


def breakdowns() -> list[Change]:
    def b(key: str, **body: Any) -> Change:
        return put("breakdown", key, body)

    def acct(key: str, name: str, column: str) -> Change:
        return b(key, name=name, column=column, table="accounts",
                 alternatives=[{"table": "dim_account", "column": column}])  # fmt: skip

    return [
        acct("segment", "Segment", "segment"),
        acct("region", "Region", "region"),
        acct("plan", "Plan", "plan"),
        acct("key_account", "Key account", "key_account"),
        b(
            "customer",
            name="Account",
            column="account_name",
            table="accounts",
            alternatives=[{"table": "dim_account", "column": "account_name"}],
            entity={
                "table": T(APP, APP, "accounts"),
                "metric": "billings",
                "status_column": "status",
                "active_values": ["active"],
                "created_column": "created_at",
            },
        ),
        b("lead_source", name="Lead source", column="lead_source"),
        b("team", name="Team", column="team"),
        b("department", name="Department", column="department"),
        b("invoice_type", name="Invoice type", column="invoice_type"),
        b("channel", name="Marketing channel", column="channel"),
    ]


def names_and_words() -> list[Change]:
    return [
        put(
            "vocabulary",
            "regions",
            {"term": "Regions", "kind": "values", "values": list(co.REGIONS)},
        ),
        put(
            "vocabulary",
            "plans",
            {
                "term": "Plans",
                "text": "Starter ($29 a seat a month), Team ($59) and Enterprise (an annual "
                "contract). EMEA Starter has been $34 a seat since 14 Sep 2026.",
            },
        ),
        put(
            "vocabulary",
            "mrr",
            {
                "term": "MRR",
                "text": "Monthly recurring revenue: what accounts pay each month for their "
                "seats. ARR is MRR × 12.",
            },
            {"answer": "2026-10-05"},
        ),
        put(
            "vocabulary",
            "segment",
            {
                "term": "Segment",
                "text": "SMB (up to about 40 seats), Mid-market (Team plan, 10 to 90 seats) and "
                "Enterprise (annual contracts).",
            },
        ),
        put(
            "vocabulary",
            "desk",
            {
                "term": "Support desks",
                "text": "Each plan has its own desk: the Self-serve desk (Starter), the Team desk "
                "(Team) and the Enterprise desk.",
            },
        ),
        *[
            put("customer", code.lower(), {"name": name, "code": code})
            for code, name, *_ in co.KEY_ACCOUNTS[:3]
        ],
    ]


def known_patterns() -> list[Change]:
    return [
        put(
            "known_pattern",
            "quarter_end_deals",
            {
                "name": "Quarter-end push: deals bunch in each quarter's last two weeks",
                "short": "the quarter-end push",
                "window": {"kind": "quarter_end_days", "days": 14},
                "metrics": ["bookings", "pipeline_open", "pipeline_cover"],
            },
        ),
    ]


def business() -> list[Change]:
    return [
        put(
            "business_fact",
            "description",
            {
                "text": "B2B workflow software sold by the seat (Starter, Team and Enterprise "
                "plans), with onboarding and implementation services. Customers in North "
                "America, EMEA and APAC, billed in US dollars. Head office in New York."
            },
        ),
        put(
            "business_fact",
            "fiscal_year",
            {
                "text": "The fiscal year is the calendar year, January to December.",
                "kind": "fiscal_year",
            },
        ),
        put(
            "goal",
            "arr_28m",
            {
                "name": "$28 million ARR by the end of 2026",
                "metric": "arr",
                "target": "28000000",
                "by": "2026-12-31",
            },
            {"upload": "Board-deck-2026-plan.pdf", "locator": "slide 2"},
        ),
        put(
            "goal",
            "revenue_fy2026",
            {
                "name": "$30 million revenue in 2026",
                "metric": "revenue",
                "target": "30000000",
                "by": "2026-12-31",
                "aggregate": "fiscal_year_total",
            },
            {"upload": "Board-deck-2026-plan.pdf", "locator": "slide 2"},
        ),
        put(
            "goal",
            "new_business_quarter",
            {
                "name": "$1.1 million of new business a quarter, to 31 Mar",
                "metric": "bookings",
                "target": NEW_BUSINESS_QUARTER,
                "period": "quarter",
                "by": "2027-03-31",
            },
            {"upload": "Board-deck-2026-plan.pdf", "locator": "slide 4"},
        ),
        put("materiality", "floor", {"amount": "10000", "source": "owner"}),
    ]


def sweep() -> list[Change]:
    """Owners, the billing-to-ledger check and the pairs."""
    p = co.PEOPLE
    return [
        put(
            "owner",
            "owen",
            {
                "name": p["sales"]["name"],
                "role": p["sales"]["role"],
                "areas": [
                    "leads",
                    "lead_to_opportunity",
                    "first_touch_hours",
                    "pipeline_created",
                    "bookings",
                    "pipeline_open",
                    "pipeline_cover",
                ],
            },
        ),
        put(
            "owner",
            "marcus",
            {
                "name": p["finance"]["name"],
                "role": p["finance"]["role"],
                "areas": [
                    "revenue",
                    "billings",
                    "collections",
                    "failed_charge_rate",
                    "days_to_pay",
                    "receivables_open",
                    "billing_ledger",
                    "payroll",
                    "marketing_spend",
                    "arr",
                    "mrr",
                ],
            },
        ),
        put(
            "owner",
            "rafael",
            {
                "name": p["support"]["name"],
                "role": p["support"]["role"],
                "areas": [
                    "tickets",
                    "first_reply_hours",
                    "backlog",
                    "satisfaction",
                    "Team desk",
                    "Self-serve desk",
                    "Enterprise desk",
                ],
            },
        ),
        put(
            "owner",
            "ingrid",
            {
                "name": p["people"]["name"],
                "role": p["people"]["role"],
                "areas": ["headcount", "leavers", "open_roles"],
            },
        ),
        put(
            "rule",
            "billing_ledger",
            {
                "kind": "reconcile",
                "text": "Billing's invoices and the ledger's billings agree week by week",
                "over": ["billings", "gl_billings"],
                "grain": "week",
            },
        ),
        put(
            "rule",
            "spend_pipeline",
            {
                "kind": "pair",
                "text": "New pipeline moves with marketing spend",
                "over": ["marketing_spend", "pipeline_created"],
                "relation": "together",
            },
        ),
    ]


def sample_ontology() -> list[Change]:
    """Every change of Lamp Software's Business Model, for one `apply`."""
    return [
        *business(),
        *names_and_words(),
        *breakdowns(),
        *rules(),
        *known_patterns(),
        *metrics(),
        *sweep(),
    ]


LISTED = sorted(AREAS)


def watches() -> list[dict[str, Any]]:
    """The sample's watches (Business Model level 3): a number someone answers for, checked
    every night against their limit. Started by the install, copied with the sample."""
    p = co.PEOPLE
    return [
        {
            "label": "Pipeline cover",
            "indicator": {"kind": "value", "metric": "pipeline_cover", "grain": "week"},
            "threshold": "3",
            "direction": "below",
            "owner_name": p["sales"]["name"],
        },
        {
            "label": "Hours to first reply at the Team desk",
            "indicator": {
                "kind": "value",
                "metric": "first_reply_hours",
                "grain": "week",
                "breakdown": "team",
                "breakdown_value": "Team desk",
            },
            "threshold": "4",
            "direction": "above",
            "owner_name": p["support"]["name"],
        },
        {
            "label": "Cancellations in EMEA",
            "indicator": {
                "kind": "value",
                "metric": "cancellations",
                "grain": "week",
                "breakdown": "region",
                "breakdown_value": "EMEA",
            },
            "threshold": "4",
            "direction": "above",
            "owner_name": p["sales"]["name"],
        },
        {
            "label": "Open roles at the Team desk",
            "indicator": {
                "kind": "value",
                "metric": "open_roles",
                "grain": "week",
                "breakdown": "team",
                "breakdown_value": "Team desk",
            },
            "threshold": "2",
            "direction": "above",
            "owner_name": p["people"]["name"],
        },
        {
            "label": "Failed card charges",
            "indicator": {"kind": "value", "metric": "failed_charge_rate", "grain": "week"},
            "threshold": "0.08",
            "direction": "above",
            "owner_name": p["finance"]["name"],
        },
    ]
