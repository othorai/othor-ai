# SPDX-License-Identifier: Apache-2.0
"""A company like the tester's (week 2, 29 Nov 2026): a Google Sheets source with customers,
invoices, invoice lines, expenses and payments tabs, and a PostgreSQL source with orders and
order_items (order_items has no date of its own). Names and kinds only, as a scan writes them:
no rows anywhere (Chat 2.0 tests, 0.43)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from othor.connectors.models import Source, SourceColumn, SourceTable
from othor.ontology import service

SHEET = "Test data_28"
PG = "neondb"
TABLES: dict[tuple[str, str], list[tuple[str, str, bool]]] = {
    (SHEET, "customers"): [
        ("customer_id", "text", False),
        ("customer_name", "text", False),
        ("contact_email", "text", True),
        ("segment", "text", False),
        ("region", "text", False),
        ("status", "text", False),
        ("credit_limit", "decimal", False),
        ("signup_date", "date", False),
    ],
    (SHEET, "invoices"): [
        ("invoice_id", "text", False),
        ("invoice_date", "date", False),
        ("customer_id", "text", False),
        ("region", "text", False),
        ("salesperson", "text", False),
        ("net_amount_inr", "decimal", False),
        ("gst_inr", "decimal", False),
        ("total_inr", "decimal", False),
        ("status", "text", False),
    ],
    (SHEET, "invoice_items"): [
        ("invoice_id", "text", False),
        ("product", "text", False),
        ("quantity", "int", False),
        ("line_value", "decimal", False),
        ("line_cost", "decimal", False),
    ],
    (SHEET, "expenses"): [
        ("expense_id", "text", False),
        ("expense_date", "date", False),
        ("category", "text", False),
        ("vendor", "text", False),
        ("amount", "decimal", False),
    ],
    (SHEET, "payments"): [
        ("payment_id", "text", False),
        ("invoice_id", "text", False),
        ("payment_date", "date", False),
        ("amount", "decimal", False),
        ("method", "text", False),
    ],
    (PG, "orders"): [
        ("order_id", "int", False),
        ("order_date", "date", False),
        ("customer_id", "int", False),
        ("net_value", "decimal", False),
    ],
    (PG, "order_items"): [
        ("order_item_id", "int", False),
        ("order_id", "int", False),
        ("product_id", "int", False),
        ("quantity", "int", False),
        ("line_cogs", "decimal", False),
    ],
    (PG, "campaigns"): [
        ("campaign_id", "int", False),
        ("start_date", "date", False),
        ("end_date", "date", False),
    ],
    (PG, "deliveries"): [
        ("delivery_id", "int", False),
        ("order_id", "int", False),
        ("delivery_date", "date", False),
    ],
}
SCHEMA = {SHEET: SHEET, PG: "public"}


def ref(source: str, table: str) -> dict[str, str]:
    return {"source": source, "schema": SCHEMA[source], "table": table}


def records() -> list[Any]:
    def metric(key: str, body: dict[str, Any]) -> Any:
        return service.put("metric", key, {"status": "active", "grain": "month", **body})

    return [
        metric(
            "net_revenue",
            {
                "name": "Net revenue",
                "unit": "inr",
                "table": ref(SHEET, "invoices"),
                "measure": {"agg": "sum", "expr": {"col": "net_amount_inr"}},
                "date": "invoice_date",
                "breakdowns": ["region"],
            },
        ),
        metric(
            "total_invoiced",
            {
                "name": "Total invoiced incl. GST",
                "unit": "inr",
                "table": ref(SHEET, "invoices"),
                "measure": {"agg": "sum", "expr": {"col": "total_inr"}},
                "date": "invoice_date",
            },
        ),
        metric(
            "new_customers",
            {
                "name": "New customers",
                "unit": "count",
                "table": ref(SHEET, "customers"),
                "measure": {"agg": "count_distinct", "expr": {"col": "customer_id"}},
                "date": "signup_date",
            },
        ),
        metric(
            "expenses",
            {
                "name": "Expenses",
                "unit": "inr",
                "table": ref(SHEET, "expenses"),
                "measure": {"agg": "sum", "expr": {"col": "amount"}},
                "date": "expense_date",
            },
        ),
        metric(
            "cogs",
            {
                "name": "Cost of goods sold",
                "unit": "inr",
                "table": ref(PG, "orders"),
                "measure": {"agg": "sum", "expr": {"col": "net_value"}},
                "date": "order_date",
            },
        ),
        metric(
            "cogs_margin",
            {
                "name": "Cost of goods sold and gross margin",
                "unit": "inr",
                "status": "needs_source",
                "needs": (
                    "order_items holds line COGS but has no date column of its own, so it cannot "
                    "be measured over a period without joining to orders."
                ),
            },
        ),
        service.put("breakdown", "region", {"name": "Region", "column": "region"}),
        service.put(
            "breakdown",
            "customer",
            {"name": "Customer", "column": "customer_id"},
        ),
        service.put(
            "goal",
            "net_revenue_by_2027_03_31",
            {
                "name": "Net revenue",
                "metric": "net_revenue",
                "target": "600000000",
                "direction": "at_least",
                "by": "2027-03-31",
                "aggregate": "fiscal_year_total",
            },
        ),
    ]


def build(s: Session, *, confirm: bool = True) -> None:
    """The tester's catalog and Business Model in the caller's tenant scope."""
    srcs: dict[str, Source] = {}
    for name, kind in ((SHEET, "gsheets"), (PG, "postgres")):
        src = Source(kind=kind, name=name, status="connected", config={}, in_setup=True)
        s.add(src)
        s.flush()
        srcs[name] = src
    for (source, table), cols in TABLES.items():
        t = SourceTable(
            source_id=srcs[source].id,
            schema=SCHEMA[source],
            name=table,
            state="done",
            row_count=100,
            use="metric_source",
            stable_key=uuid.uuid4().hex[:16],
        )
        s.add(t)
        s.flush()
        for i, (c, kind, personal) in enumerate(cols):
            s.add(
                SourceColumn(
                    table_id=t.id,
                    position=i,
                    name=c,
                    data_type=kind,
                    kind=kind,
                    is_personal=personal,
                )
            )
    s.flush()
    service.apply(s, records(), actor="owner-1", reason="tester")
    if confirm:
        service.confirm(s, actor="owner-1")
    s.flush()
