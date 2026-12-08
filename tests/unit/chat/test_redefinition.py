# SPDX-License-Identifier: Apache-2.0
"""0.43 section 6a (tester #6, eval 23/74): a note that says how a number is counted is never
saved (it would contradict the number's definition); code says how it's counted now and what a
new definition needs. A part's own definition may be redrafted (its date column), checked
against the catalogue."""

from __future__ import annotations

import datetime as dt
import json

from othor.chat import changes
from othor.chat import service as chat
from tests.unit.chat.fakes import Scripted

TODAY = dt.date(2026, 11, 30)
LINE = "New customers should be counted from the first invoice date."


def test_a_contradicting_note_is_never_saved(staples) -> None:  # type: ignore[no-untyped-def]
    note = {
        "op": "put",
        "type": "vocabulary",
        "key": "new_customer",
        "body_json": json.dumps(
            {"term": "New customer", "text": "A new customer is counted from their first invoice."}
        ),
    }
    gw = Scripted({"changes": [note], "reply": "I've saved your definition.", "clarify": None})
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:new_customers")
        m = changes.draft(s, gw, staples.company(s), t, LINE, actor="o", today=TODAY)
        assert m is not None and not (m.proposal or {}).get("items")
        assert m.text.startswith("I haven't saved that as a note: New customers is counted by")
        assert "signup date" in m.text and "first invoice date in invoices" in m.text
        assert "I've saved" not in m.text and "ask your" not in m.text.lower()
        # the model saw the invoices tab (#208)
        inputs = gw.calls[0][2]
        assert any(x["table"] == "invoices" for x in inputs["tables"])


def test_a_first_date_asked_with_nothing_drafted_names_the_table(staples) -> None:  # type: ignore[no-untyped-def]
    """0.43.1 (eval 23/52/74): the live model drafted nothing and said it can't yet; code says
    how the number is counted now and where the first date is (the invoices tab), with no line
    about a note (none was drafted)."""
    said = "I can't set this up yet: a number here can only count rows by a date column."
    gw = Scripted({"changes": [], "reply": said, "clarify": None})
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:new_customers")
        m = changes.draft(s, gw, staples.company(s), t, LINE, actor="o", today=TODAY)
        assert m is not None and not (m.proposal or {}).get("items")
        assert m.text.startswith("New customers is counted by signup date from customers.")
        assert "first invoice date in invoices" in m.text
        assert "note" not in m.text


def test_an_ordinary_reply_with_nothing_drafted_stays(staples) -> None:  # type: ignore[no-untyped-def]
    said = "Expenses can't be split that way yet; tell me which column holds it."
    gw = Scripted({"changes": [], "reply": said, "clarify": None})
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:expenses")
        m = changes.draft(
            s, gw, staples.company(s), t, "Expenses should be lower", actor="o", today=TODAY
        )
        assert m is not None and m.text == said


def test_a_parts_date_can_be_redrafted(staples) -> None:  # type: ignore[no-untyped-def]
    change = {
        "op": "put",
        "type": "metric",
        "key": "expenses",
        "body_json": json.dumps({"date": "expense_date", "measure": {"agg": "count"}}),
    }
    gw = Scripted({"changes": [change], "reply": "", "clarify": None})
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:expenses")
        m = changes.draft(
            s,
            gw,
            staples.company(s),
            t,
            "count expenses instead of summing them",
            actor="o",
            today=TODAY,
        )
        assert m is not None
        (it,) = m.proposal["items"]
        assert it["change"]["body"]["measure"] == {"agg": "count"}
        assert m.text.startswith("Here is the change to Expenses")


def test_someone_who_cant_apply_is_told_who_can(staples) -> None:  # type: ignore[no-untyped-def]
    change = {
        "op": "put",
        "type": "metric",
        "key": "expenses",
        "body_json": json.dumps({"measure": {"agg": "count"}}),
    }
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:expenses")
        m = changes.draft(
            s,
            Scripted({"changes": [change], "reply": "", "clarify": None}),
            staples.company(s),
            t,
            "count expenses",
            actor="o",
            today=TODAY,
            admin=False,
        )
        assert m is not None and "An admin of your company can apply this" in m.text
