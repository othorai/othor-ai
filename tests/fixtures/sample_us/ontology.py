# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak's Business Model, built by hand as indigodemo's was (docs/plans/sample-us.md).

Net revenue = invoiced sales before sales tax (void invoices left out) − credit memos − trade
promotion (GL 4410). Cost of goods = GL 5000–5200; freight = GL 6210; fuel surcharge = GL 6215.
Cases shipped from the warehouse's shipment lines, Fresno's nut butters converted from eaches (12 to a case).
"""

from __future__ import annotations

from typing import Any

from othor.ontology.service import Change, put
from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.generate import DW, ERP
from tests.fixtures.sample_us.sheets import FLASH

CONFIRMED = {"confirmed_by": co.OWNER["name"], "confirmed_at": "2026-09-21"}
EACH_TO_CASE = "0.0833333333333333"  # 1 / 12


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


AS_OF = {"param": "as_of"}

AREAS = {
    "net_revenue": "Sales",
    "orders": "Sales",
    "average_order_value": "Sales",
    "trade_spend": "Sales",
    "gross_margin": "Finance",
    "cash_balance": "Finance",
    "cases_shipped": "Operations",
    "freight_per_case": "Operations",
    "fuel_surcharge_per_case": "Operations",
    "on_time_shipping": "Operations",
    "transit_days": "Operations",
    "receivables_over_60": "Collections",
    "dso": "Collections",
    "collections": "Collections",
    "active_customers": "Customers",
}


def _metric(key: str, **body: Any) -> Change:
    if key in AREAS and body.get("listed", True):
        body = {**body, "area": AREAS[key]}
    return put("metric", key, body, {"from": "Sunny Oak Business Model"})


def metrics() -> list[Change]:
    inv = T(ERP, ERP, "invoices")
    cm = T(ERP, ERP, "credit_memos")
    gl = T(ERP, ERP, "gl_entries")
    rec = T(ERP, ERP, "receivables")
    bank = T(ERP, ERP, "bank_ledger")
    lines = T(ERP, ERP, "invoice_lines")
    ship = T(DW, "dw", "fact_shipment")
    sline = T(DW, "dw", "fact_shipment_line")
    orders = T(DW, "dw", "fact_order")
    hidden = {"listed": False, "status": "active"}
    open_amount = {
        "case": [[op("is_null", col("paid_date")), op("-", col("amount"), col("paid_amount"))]],
        "else": col("amount"),
    }
    open_as_of = [
        op("<=", col("invoice_date"), AS_OF),
        op("or", op("is_null", col("paid_date")), op(">", col("paid_date"), AS_OF)),
    ]
    return [
        # --- net revenue and its parts ----------------------------------------------------
        _metric(
            "invoiced_value",
            name="Invoiced sales",
            family="net_revenue",
            variant="invoiced",
            table=inv,
            measure={"agg": "sum", "expr": col("net_amount")},
            date="invoice_date",
            breakdowns=["region", "channel", "customer"],
            grain="month",
            evidence=["invoice_no", "invoice_date", "net_amount"],
            **hidden,
        ),
        _metric(
            "credit_memo_value",
            name="Credit memos",
            family="net_revenue",
            variant="credit_memos",
            table=cm,
            measure={"agg": "sum", "expr": col("amount")},
            date="memo_date",
            breakdowns=["region", "channel", "customer"],
            grain="month",
            **hidden,
        ),
        _metric(
            "trade_spend",
            name="Trade promotion",
            family="net_revenue",
            variant="trade",
            grain="week",
            description="Promotion allowances booked to GL 4410, by week",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(4410))],
            breakdowns=["region", "channel", "customer"],
            **CONFIRMED,
        ),
        _metric(
            "net_revenue",
            name="Net revenue",
            family="net_revenue",
            grain="month",
            unit="inr",
            description="Invoiced sales before sales tax, less credit memos and trade promotion",
            formula=op(
                "-",
                op("-", m("invoiced_value", "zero"), m("credit_memo_value", "zero")),
                m("trade_spend", "zero"),
            ),
            breakdowns=["region", "channel", "customer"],
            headline=True,
            **CONFIRMED,
        ),
        _metric(
            "line_revenue",
            name="Invoiced line value",
            family="net_revenue",
            variant="by_plant",
            table=lines,
            measure={"agg": "sum", "expr": col("net_amount")},
            date="invoices.invoice_date",
            breakdowns=["plant", "product_line"],
            grain="month",
            **hidden,
        ),
        # --- margin, cases, freight --------------------------------------------------------
        _metric(
            "cogs",
            name="Cost of goods",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("in", col("account_code"), lit(5000), lit(5100), lit(5200))],
            breakdowns=["plant"],
            grain="month",
            **hidden,
        ),
        _metric(
            "gross_margin",
            name="Gross margin",
            unit="percent",
            grain="month",
            description="(Net revenue − cost of goods) ÷ net revenue",
            formula=op("/", op("-", m("net_revenue", "zero"), m("cogs", "zero")), m("net_revenue")),
            headline=True,  # +4 headline numbers (owner, 14 Dec 2026)
            **CONFIRMED,
        ),
        _metric(
            "freight",
            name="Freight",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(6210))],
            breakdowns=["plant"],
            grain="month",
            **hidden,
        ),
        _metric(
            "cases_shipped",
            name="Cases shipped",
            unit="count",
            grain="day",
            description="Cases on shipment lines; Fresno nut butters counted in eaches, ÷ 12",
            table=sline,
            measure={"agg": "sum", "expr": col("qty")},
            date="ship_date",
            breakdowns=["plant"],
            evidence=["shipment_no", "ship_date", "plant", "uom"],
            headline=True,
            at_stake={"metric": "line_revenue"},
            **CONFIRMED,
        ),
        _metric(
            "freight_per_case",
            name="Freight per case",
            grain="month",
            description="Freight (GL 6210) ÷ cases shipped",
            formula=op("/", m("freight", "zero"), m("cases_shipped")),
            breakdowns=["plant"],
            headline=True,  # +4 headline numbers (owner, 14 Dec 2026)
            **CONFIRMED,
        ),
        # U12 (External Signals A, owner 18 Dec 2026): Fresno's carrier bills a fuel surcharge
        # on its own account, so it can be tested against crude oil without touching freight
        _metric(
            "fuel_surcharge",
            name="Fuel surcharge",
            table=gl,
            measure={"agg": "sum", "expr": col("amount")},
            date="entry_date",
            filters=[op("=", col("account_code"), lit(6215))],
            breakdowns=["plant"],
            grain="month",
            **hidden,
        ),
        _metric(
            "fuel_surcharge_per_case",
            name="Fuel surcharge per case",
            grain="month",
            description="The fuel surcharge carriers add to freight bills (GL 6215) ÷ cases shipped",
            formula=op("/", m("fuel_surcharge", "zero"), m("cases_shipped")),
            breakdowns=["plant"],
            good_when="down",
            **CONFIRMED,
        ),
        _metric(
            "on_time_shipping",
            name="On-time shipping",
            unit="percent",
            grain="day",
            description="Share of shipments that left by the promised date",
            table=ship,
            measure={
                "agg": "avg",
                "expr": {
                    "case": [[op("<=", col("ship_date"), col("promised_date")), lit(1)]],
                    "else": lit(0),
                },
            },
            date="ship_date",
            breakdowns=["plant"],
            at_stake={"metric": "line_revenue"},
            headline=True,  # +4 headline numbers (owner, 14 Dec 2026)
            **CONFIRMED,
        ),
        _metric(
            "transit_days",
            name="Days in transit",
            unit="days",
            grain="day",
            description="Days from leaving the plant to delivery, average and spread",
            table=ship,
            measure={
                "agg": "avg",
                "expr": {"fn": "days_between", "args": [col("delivered_at"), col("shipped_at")]},
            },
            date="delivered_date",
            filters=[op("not_null", col("delivered_at"))],
            breakdowns=["plant"],
            at_stake={"metric": "line_revenue"},
            **CONFIRMED,
        ),
        _metric(
            "transit_days_spread",
            name="Days in transit spread",
            unit="days",
            grain="day",
            family="transit_days",
            variant="spread",
            table=ship,
            measure={
                "agg": "stddev",
                "expr": {"fn": "days_between", "args": [col("delivered_at"), col("shipped_at")]},
            },
            date="delivered_date",
            filters=[op("not_null", col("delivered_at"))],
            breakdowns=["plant"],
            **hidden,
        ),
        # --- receivables, DSO, cash, collections -------------------------------------------
        _metric(
            "receivables_open",
            name="Open receivables",
            kind="snapshot",
            grain="day",
            table=rec,
            measure={"agg": "sum", "expr": open_amount},
            filters=open_as_of,
            breakdowns=["customer", "region"],
            family="receivables",
            variant="open",
            **hidden,
        ),
        _metric(
            "receivables_over_60",
            name="Receivables over 60 days",
            kind="snapshot",
            grain="day",
            description="Open invoices more than 60 days past due",
            table=rec,
            measure={"agg": "sum", "expr": open_amount},
            filters=[
                *open_as_of,
                op(">", {"fn": "days_between", "args": [AS_OF, col("due_date")]}, lit(60)),
            ],
            breakdowns=["customer", "region"],
            family="receivables",
            headline=True,
            **CONFIRMED,
        ),
        _metric(
            "dso",
            name="Days sales outstanding",
            unit="days",
            grain="month",
            description="Open receivables ÷ net revenue × days in the period",
            formula=op(
                "*", op("/", m("receivables_open"), m("net_revenue")), {"fn": "days_in_period"}
            ),
            headline=True,  # +4 headline numbers (owner, 14 Dec 2026)
            **CONFIRMED,
        ),
        _metric(
            "cash_balance",
            name="Cash balance",
            kind="snapshot",
            grain="day",
            table=bank,
            description="Closing balance across the bank accounts",
            measure={"agg": "last", "expr": col("balance")},
            last_by={"partition": ["bank"], "order": ["entry_date", "entry_id"]},
            filters=[op("<=", col("entry_date"), AS_OF)],
            breakdowns=["bank"],
            **CONFIRMED,
        ),
        _metric(
            "collections",
            name="Collections",
            grain="week",
            description="Payments received against invoices",
            table=rec,
            measure={"agg": "sum", "expr": col("paid_amount")},
            date="paid_date",
            filters=[op("not_null", col("paid_date"))],
            breakdowns=["customer"],
            **CONFIRMED,
        ),
        _metric(
            "active_customers",
            name="Active customers",
            unit="count",
            kind="snapshot",
            grain="month",
            description="Accounts with an invoice in the last 90 days",
            table=inv,
            measure={"agg": "count_distinct", "expr": col("customer_id")},
            filters=[
                op("<=", col("invoice_date"), AS_OF),
                op(">", col("invoice_date"), {"fn": "add_days", "args": [AS_OF, lit(-90)]}),
            ],
            breakdowns=["region"],
            **CONFIRMED,
        ),
        # --- orders (the warehouse) ---------------------------------------------------------
        _metric(
            "orders",
            name="Orders",
            unit="count",
            grain="day",
            description="Count and value of orders placed",
            table=orders,
            measure={"agg": "count"},
            date="order_date",
            breakdowns=["region", "channel", "customer"],
            family="orders",
            **CONFIRMED,
        ),
        _metric(
            "orders_value",
            name="Order value",
            family="orders",
            variant="value",
            table=orders,
            measure={"agg": "sum", "expr": col("amount")},
            date="order_date",
            breakdowns=["region", "channel", "customer"],
            grain="day",
            **hidden,
        ),
        _metric(
            "average_order_value",
            name="Average order value",
            grain="month",
            description="Order value ÷ orders",
            formula=op("/", m("orders_value"), m("orders")),
            breakdowns=["region", "channel"],
            distribution={"metric": "orders_value", "key": "order_no"},
            **CONFIRMED,
        ),
    ]


def rules() -> list[Change]:
    def r(key: str, **body: Any) -> Change:
        return put("rule", key, body, {"from": "Sunny Oak Business Model"})

    inv = T(ERP, ERP, "invoices")
    cust = T(ERP, ERP, "customers")

    def join(key: str, table: dict[str, str], to: dict[str, str], a: str, b: str) -> Change:
        return r(key, kind="join", table=table, to=to, on=[(a, b)])

    return [
        r(
            "revenue_book_of_record",
            kind="book_of_record",
            concept="revenue",
            source=ERP,
            over=[FLASH],
            text="Revenue is before sales tax; the ERP wins over the Weekly Flash",
        ),
        r(
            "void_invoices",
            kind="filter",
            table=inv,
            expr=op("<>", col("status"), lit("VOID")),
            text="Void invoices are left out (each was re-issued under a new number)",
        ),
        r(
            "eaches_to_cases",
            kind="unit_conversion",
            table=T(DW, "dw", "fact_shipment_line"),
            column="qty",
            when=op("=", col("uom"), lit("EA")),
            factor=EACH_TO_CASE,
            to_unit="cases",
            text="Fresno nut butters are counted in eaches, 12 to a case",
        ),
        r(
            "late_credit_memos",
            kind="reread",
            table=T(ERP, ERP, "credit_memos"),
            days=10,
            text="Months are re-read for 10 days after month end",
        ),
        join("join_invoices_customers", inv, cust, "customer_id", "customer_id"),
        join("join_credit_memos_customers", T(ERP, ERP, "credit_memos"), cust, "customer_id", "customer_id"),
        join("join_gl_customers", T(ERP, ERP, "gl_entries"), cust, "customer_id", "customer_id"),
        join("join_receivables_customers", T(ERP, ERP, "receivables"), cust, "customer_id", "customer_id"),
        join("join_lines_invoices", T(ERP, ERP, "invoice_lines"), inv, "invoice_id", "invoice_id"),
        join("join_lines_items", T(ERP, ERP, "invoice_lines"), T(ERP, ERP, "items"), "item_code", "item_code"),
        join("join_orders_customers", T(DW, "dw", "fact_order"), T(DW, "dw", "dim_customer"), "customer_key", "customer_key"),
        r(
            "plant_from_item_code_lines",
            kind="join",
            table=T(ERP, ERP, "invoice_lines"),
            column="item_code",
            vocabulary="plant_codes",
            text="Plant from the item code prefix",
        ),
    ]  # fmt: skip


def breakdowns() -> list[Change]:
    def b(key: str, **body: Any) -> Change:
        return put("breakdown", key, body)

    return [
        b(
            "region",
            name="Region",
            column="region",
            table="customers",
            alternatives=[{"table": "dim_customer", "column": "region"}],
        ),
        b(
            "channel",
            name="Channel",
            column="channel",
            table="customers",
            alternatives=[{"table": "dim_customer", "column": "channel"}],
        ),
        b(
            "customer",
            name="Customer",
            column="customer_name",
            table="customers",
            alternatives=[{"table": "dim_customer", "column": "customer_name"}],
            entity={
                "table": T(ERP, ERP, "customers"),
                "metric": "invoiced_value",
                "status_column": "status",
                "active_values": ["active"],
                "identity_column": "ein",
                "created_column": "created_at",
            },
        ),
        b("plant", name="Plant", column="plant", vocabulary="plant_codes"),
        b("product_line", name="Product line", column="product_line", table="items"),
        b("bank", name="Bank account", column="bank"),
    ]


def names_and_words() -> list[Change]:
    return [
        put(
            "vocabulary",
            "plant_codes",
            {
                "term": "Plants",
                "kind": "prefix_map",
                "column": "item_code",
                "entries": {"CR-": "Cedar Rapids", "FR-": "Fresno"},
                "text": "Cedar Rapids, Iowa (item codes CR-), Fresno, California (FR-)",
            },
            {"from": "PostgreSQL scan"},
        ),
        put(
            "vocabulary",
            "regions",
            {"term": "Regions", "kind": "values", "values": list(co.REGIONS)},
        ),
        put(
            "vocabulary",
            "revenue",
            {
                "term": "Revenue",
                "text": "Invoiced sales before sales tax, less credit memos and trade promotion. "
                "Where the Weekly Flash and the ERP disagree, the ERP wins.",
            },
            {"answer": "2026-09-21"},
        ),
        put(
            "vocabulary",
            "customer",
            {"term": "Customer", "text": "The bill-to account in the ERP, not the buyer."},
        ),
        put(
            "vocabulary",
            "case",
            {
                "term": "Case",
                "text": "A shipping case: 12 jars or bags, 24 bars, 6 or 4 club packs.",
            },
        ),
        *[
            put("customer", a.code.lower(), {"name": a.name, "code": a.code})
            for a in co.accounts()
            if a.code in ("C1001", "C1002", "C1003", "C1012", "C1013")
        ],
    ]


def all_numbers() -> list[str]:
    every = [*metrics(), *mis()]
    return sorted({c.key for c in every if c.type == "metric"})


def known_patterns() -> list[Change]:
    return [
        put(
            "known_pattern",
            "thanksgiving_week",
            {
                "name": "Thanksgiving week: orders stock up the week before and go quiet that Friday",
                "short": "Thanksgiving week",
                "window": {
                    "kind": "week_of",
                    "dates": ["2024-11-28", "2025-11-27", "2026-11-26"],
                },
                "metrics": all_numbers(),
            },
        ),
        put(
            "known_pattern",
            "fresno_shutdown",
            {
                "name": "Fresno plant maintenance shutdown, 6–17 July",
                "window": {"kind": "annual", "start": "07-06", "end": "07-17"},
                "settle_days": 7,
                "short": "the Fresno shutdown",
                "plant": "Fresno",
            },
        ),
        put(
            "known_pattern",
            "quarter_end_push",
            {
                "name": "Quarter-end push, last 5 days of each quarter",
                "window": {"kind": "quarter_end_days", "days": 5},
                "metrics": [k for k in all_numbers() if k != "receivables_over_60"],
            },
        ),
        put(
            "known_pattern",
            "harborview_pause",
            {
                "name": "Harborview Grocers paused orders for a warehouse move, back after New Year's",
                "window": {"kind": "range", "start": "2026-10-15", "end": "2027-01-03"},
                "entity": "Harborview Grocers",
                "answered_on": "2026-10-20",
            },
            {"answer": "2026-10-20"},
        ),
    ]


def business() -> list[Change]:
    return [
        put(
            "business_fact",
            "description",
            {
                "text": "Packaged snack foods: granola, snack bars, nut butters and trail mix, "
                "sold by the case to US grocery chains, warehouse clubs, convenience and "
                "foodservice distributors and its own web store. Two plants, Cedar Rapids, "
                "Iowa and Fresno, California."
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
            "business_fact",
            "sales_tax",
            {
                "text": "Wholesale sales are for resale and carry no sales tax; web-store and "
                "corporate-dining sales are taxed at the ship-to state's rate.",
                "kind": "other",
            },
        ),
        put(
            "goal",
            "fy2026_net_revenue",
            {
                "name": "$85 million net revenue in 2026",
                "metric": "net_revenue",
                "target": "85000000",
                "by": "2026-12-31",
                "aggregate": "fiscal_year_total",
            },
            {"upload": "Board-deck-Q3-2026.pdf", "locator": "slide 3"},
        ),
        # four more goals from the same board deck (owner, 14 Dec 2026): each one a number the
        # brief already shows, so What's ahead has a row per area, not just revenue
        put(
            "goal",
            "net_revenue_quarter_20m",
            {
                "name": "$20 million net revenue a quarter, to 31 Mar",
                "metric": "net_revenue",
                "target": "20000000",
                "period": "quarter",
                "by": "2027-03-31",
            },
            {"upload": "Board-deck-Q3-2026.pdf", "locator": "slide 3"},
        ),
        put(
            "goal",
            "gross_margin_29",
            {
                "name": "Gross margin at 29% or better by 31 Mar",
                "metric": "gross_margin",
                "target": "0.29",
                "by": "2027-03-31",
            },
            {"upload": "Board-deck-Q3-2026.pdf", "locator": "slide 4"},
        ),
        put(
            "goal",
            "dso_under_40",
            {
                "name": "DSO under 40 days by 31 Mar",
                "metric": "dso",
                "target": "40",
                "direction": "at_most",
                "by": "2027-03-31",
            },
            {"upload": "Board-deck-Q3-2026.pdf", "locator": "slide 4"},
        ),
        put(
            "goal",
            "net_revenue_month_6_5m",
            {
                "name": "$6.5 million net revenue every month, to 31 Mar",
                "metric": "net_revenue",
                "target": "6500000",
                "period": "month",
                "by": "2027-03-31",
            },
            {"upload": "Board-deck-Q3-2026.pdf", "locator": "slide 4"},
        ),
        put("materiality", "floor", {"amount": "25000", "source": "owner"}),
    ]


def sweep() -> list[Change]:
    """Owners, the credit-review limit, the shipped-not-invoiced check and the two pairs."""
    return [
        put(
            "owner",
            "tessa",
            {
                "name": co.PEOPLE["sales"]["name"],
                "role": co.PEOPLE["sales"]["role"],
                "areas": [
                    "orders",
                    "customer",
                    "missing_records",
                    "average_order_value",
                    "trade_spend",
                ],
            },
        ),
        put(
            "owner",
            "grant",
            {
                "name": co.PEOPLE["finance"]["name"],
                "role": co.PEOPLE["finance"]["role"],
                "areas": [
                    "net_revenue",
                    "receivables",
                    "dso",
                    "cash_balance",
                    "collections",
                    "shipped_invoiced",
                    "flash_erp",
                ],
            },
        ),
        put(
            "owner",
            "ray",
            {
                "name": co.PEOPLE["operations"]["name"],
                "role": co.PEOPLE["operations"]["role"],
                "areas": [
                    "on_time_shipping",
                    "transit_days",
                    "cases_shipped",
                    "freight",
                    "freight_cases",
                    "Fresno",
                    "Cedar Rapids",
                ],
            },
        ),
        put(
            "rule",
            "credit_review_limit",
            {
                "kind": "threshold",
                "text": "Orders over $25,000 need a credit review",
                "table": T(ERP, ERP, "sales_orders"),
                "column": "amount",
                "limit": "25000",
                "band": "2500",
                "label": "credit review limit",
            },
        ),
        put(
            "rule",
            "join_orders_shipments",
            {
                "kind": "join",
                "text": "An order's shipment, by order number",
                "table": T(DW, "dw", "fact_order"),
                "to": T(DW, "dw", "fact_shipment"),
                "on": [["order_no", "order_no"]],
            },
        ),
        put(
            "rule",
            "shipped_invoiced",
            {
                "kind": "reconcile",
                "text": "Every shipped order is invoiced in the ERP within 30 days",
                "table": T(DW, "dw", "fact_order"),
                "to": T(ERP, ERP, "invoices"),
                "on": [["order_no", "order_ref"]],
                "date": "fact_shipment.ship_date",
                "column": "amount",
                "when": op("=", col("status"), lit("Shipped")),
                "days": 30,
                "label": "orders",
            },
        ),
        put(
            "rule",
            "freight_cases",
            {
                "kind": "pair",
                "text": "Freight moves with cases shipped",
                "over": ["freight", "cases_shipped"],
                "relation": "together",
            },
        ),
        put(
            "rule",
            "promotion_orders",
            {
                "kind": "pair",
                "text": "Trade promotion runs ahead of orders",
                "over": ["trade_spend", "orders_value"],
                "relation": "leads",
            },
        ),
    ]


def mis() -> list[Change]:
    """The Weekly Flash: its Sales tab as a variant of invoiced sales, in $ thousands, checked
    against the ERP week by week."""
    tab = T(FLASH, FLASH, "Sales by region")
    return [
        _metric(
            "flash_sales",
            name="Invoiced sales (Weekly Flash)",
            family="net_revenue",
            variant="flash",
            table=tab,
            measure={"agg": "sum", "expr": col("sales")},
            date="week_ending",
            grain="week",
            listed=False,
            status="active",
        ),
        put(
            "rule",
            "flash_thousands",
            {
                "kind": "unit_conversion",
                "text": "The Weekly Flash is in $ thousands: × 1,000",
                "table": tab,
                "column": "sales",
                "when": op("not_null", col("sales")),
                "factor": "1000",
            },
        ),
        put(
            "rule",
            "flash_erp",
            {
                "kind": "reconcile",
                "text": "The Weekly Flash and the ERP agree week by week",
                "over": ["invoiced_value", "flash_sales"],
                "grain": "week",
            },
        ),
    ]


# The Weekly Flash's dates are Google Sheets' en_US default, M/D/YYYY ("11/21/2026"). Since #385
# (14 Dec 2026) the Sheets reader reads them, and "Sales ($K)" is scaled × 1,000 by the reader
# itself. Turning U10b on is the owner's call (docs/plans/sample-us.md): set this True, drop the
# `flash_thousands` rule in `mis()` (the reader already scales $K; the rule would scale twice),
# and add U10b to the nights' golden. Until then the Business Model leaves the Flash out; the
# source stays connected.
FLASH_READABLE = False


def sample_ontology(*, with_flash: bool = FLASH_READABLE) -> list[Change]:
    """Every change of Sunny Oak's Business Model, for one `apply`."""
    return [
        *business(),
        *names_and_words(),
        *breakdowns(),
        *rules(),
        *known_patterns(),
        *metrics(),
        *sweep(),
        *(mis() if with_flash else []),
    ]


LISTED = sorted(AREAS)


def watches() -> list[dict[str, Any]]:
    """The sample's watches (Business Model level 3, owner 14 Dec 2026): a number the owner
    cares about, checked every night against their limit. Started by the install and copied
    with the sample (they are app rows, not Business Model records)."""
    ops, fin = co.PEOPLE["operations"]["name"], co.PEOPLE["finance"]["name"]
    return [
        {
            "label": "On-time shipping at Cedar Rapids",
            "indicator": {
                "kind": "value",
                "metric": "on_time_shipping",
                "grain": "week",
                "breakdown": "plant",
                "breakdown_value": "Cedar Rapids",
            },
            "threshold": "0.95",
            "direction": "below",
            "owner_name": ops,
        },
        {
            "label": "Days sales outstanding",
            "indicator": {"kind": "value", "metric": "dso", "grain": "month"},
            "threshold": "40",
            "direction": "above",
            "owner_name": fin,
        },
    ]
