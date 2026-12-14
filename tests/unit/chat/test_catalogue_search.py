# SPDX-License-Identifier: Apache-2.0
"""catalogue_search (Chat 2.0, M43.3, #208): words → tables and columns by name, never values,
never personal columns; the change chat's tables found by stems and the numbers named."""

from __future__ import annotations

import json

from othor.home import changes as hc
from othor.ontology import catalogue_search as cs


def test_stems_and_plurals() -> None:
    assert cs.stem("invoices") == "invoice"
    assert cs.stem("categories") == "category"
    assert cs.stem("dispatches") == "dispatch"
    assert cs.tokens("Count New customers from the first invoice date") == [
        "customer",
        "invoice",
        "date",
    ]


def test_invoice_finds_the_invoices_tab_and_its_date(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        got = cs.search(s, "New customers should be counted from the first invoice date")
    tables = [h["table"] for h in got]
    assert tables[0] == "invoices"  # invoice (stem) + invoice_date + invoice_id
    inv = got[0]
    assert "invoice_date" in inv["matched"]
    assert {"name": "invoice_date", "kind": "date"} in inv["columns"]
    assert "Net revenue" in inv["read_by"]
    assert "customers" in tables  # the number the words name reads it


def test_never_a_personal_column_or_a_value(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        got = cs.search(s, "customers contact email")
    text = json.dumps(got)
    assert "contact_email" not in text
    assert set(got[0]) == {
        "source",
        "schema",
        "table",
        "use",
        "rows",
        "matched",
        "read_by",
        "columns",
    }


def test_the_change_chat_sees_the_invoices_tab(staples) -> None:  # type: ignore[no-untyped-def]
    """#208: the line said "invoice", the table is `invoices`; the subject number reads
    `customers`. Both go to the model, by name."""
    with staples.session() as s:
        got = hc.tables_named(
            s, "New customers should be counted from the first invoice date", "metric:new_customers"
        )
        names = {t["table"] for t in got}
        assert {"invoices", "customers"} <= names
        inv = next(t for t in got if t["table"] == "invoices")
        assert "invoice_date" in inv["dates"]
        inputs = hc.model_inputs(
            s,
            "count from invoice date",
            "metric:new_customers",
            __import__("datetime").date(2026, 11, 30),
        )
        assert any(t["table"] == "expenses" for t in inputs["table_names"])  # every table's name


def test_the_tool_goes_through_the_gate(staples) -> None:  # type: ignore[no-untyped-def]
    import datetime as dt

    from othor import tools

    with staples.session() as s:
        ctx = tools.Ctx(s, None, staples.company(s), dt.date(2026, 11, 30))
        card = tools.call(ctx, "catalogue_search", {"words": "invoice date"}, actor="owner-1")
        assert card.tool == "catalogue_search"
        assert any("invoices" in f[0] for f in card.facts)
        assert any("invoice_date" in f[1] for f in card.facts)
        assert card.provenance.get("tables")
