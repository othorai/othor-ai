# SPDX-License-Identifier: Apache-2.0
"""The model reads only what code couldn't, and code checks every change it drafts (U3): a
number not in the document, a table not in the catalogue, a quote not in the text or a type it
may not change → dropped; the model's own words are never a row's line; it never sees a row."""

from __future__ import annotations

import json
from typing import Any

from othor.ai.gateway import Result
from tests.unit.bm_document.helpers import export, ref_of, rows, set_field, upload

NEW_RULE = "Freight per metre leads metres dispatched by a month"


class FakeGateway:
    def __init__(self, changes: list[dict[str, Any]]) -> None:
        self.changes, self.calls = changes, []

    def complete(self, company_id: Any, prompt: str, version: str, inputs: Any, **kw: Any):
        self.calls.append((prompt, version, inputs))
        return Result({"changes": self.changes}, None, "passed")


def _ch(entry, op, type_, key, body, quote):
    return {
        "entry": entry,
        "op": op,
        "type": type_,
        "key": key,
        "body_json": json.dumps(body) if body is not None else "",
        "quote": quote,
    }


def test_only_checked_changes_become_rows(bm, settings):
    doc, data = export(bm, settings, "md")
    r = ref_of(doc, "rule", "freight_metres")
    md = set_field(data.decode(), r, "Rule", NEW_RULE)
    good = _ch(
        r,
        "put",
        "rule",
        "freight_metres",
        {
            "kind": "pair",
            "text": NEW_RULE,
            "over": ["freight", "metres_dispatched"],
            "relation": "leads",
        },
        NEW_RULE,
    )
    bad = [
        # a number that isn't in the document
        _ch(
            r,
            "put",
            "goal",
            "made_up",
            {"name": "Made up", "metric": "net_revenue", "target": "999000", "by": "2027-03-31"},
            NEW_RULE,
        ),
        # a table that isn't in the catalogue
        _ch(
            r,
            "put",
            "metric",
            "secret",
            {
                "name": "Secret",
                "table": {"source": "erp_db", "schema": "erp_db", "table": "payroll"},
                "measure": {"agg": "sum", "expr": {"col": "salary"}},
                "date": "paid_on",
            },
            NEW_RULE,
        ),
        # a quote that isn't in the document
        _ch(r, "put", "vocabulary", "x", {"term": "X", "text": "Y"}, "words nobody wrote here"),
        # a type the document may not change
        _ch(
            r,
            "put",
            "table_use",
            "t",
            {"source_id": "a", "schema": "b", "table": "c", "use": None},
            NEW_RULE,
        ),
    ]
    gw = FakeGateway([good, *bad])
    imp = upload(bm, settings, "e.md", md.encode(), gateway=gw)
    got = rows(imp)
    assert [(x["ref"], x["kind"]) for x in got] == [(r, "change")]
    assert got[0]["quote"] == NEW_RULE
    assert got[0]["act"]["changes"][0]["body"]["relation"] == "leads"
    assert imp.rows["notes"]["model"] is True
    ((prompt, version, inputs),) = gw.calls
    assert (prompt, version) == ("bm_document", "v1")
    assert set(inputs) == {"entries", "records", "breakdowns", "tables", "calendar"}
    assert [e["id"] for e in inputs["entries"]] == [r]  # only what code couldn't read
    sent = json.dumps(inputs)
    for t in inputs["tables"]:
        assert set(t) == {"source", "schema", "table", "columns", "dates"}  # names only
    assert "rows" not in sent and "Ravira Exports Pvt" not in sent


def test_without_a_model_the_rest_waits_for_the_chat(bm, settings):
    doc, data = export(bm, settings, "md")
    r = ref_of(doc, "rule", "freight_metres")
    md = set_field(data.decode(), r, "Rule", NEW_RULE)
    imp = upload(bm, settings, "e.md", md.encode())
    (row,) = rows(imp)
    assert (row["ref"], row["kind"], row["ticked"]) == (r, "chat", False)
    assert row["quote"] == NEW_RULE
    assert imp.rows["notes"]["model"] is False


def test_a_new_goal_from_the_model_keeps_a_percent_as_a_share_and_its_own_number(bm, settings):
    """The real model, 27 Nov 2026: "exports to stay at 40% or more" was drafted as target 40
    (4,000% for a number in percent) and named "G3", the number of a goal already there. Code
    keeps the owner's 40% as the share 0.4, as the goal editor saves it, and a new entry never
    borrows another's number."""
    doc, _data = export(bm, settings, "md")
    taken = ref_of(doc, "goal", "dso_under_45")
    words = "We want exports to stay at 40% or more this year."
    note = (
        "Our pricing note\n\n## 2 · Goals\n\n### DSO under 45 days by 31 Mar\n"
        f"- Target: at most 42 days\n\n{words}\n"
    )
    goal = {
        "name": "Exports at 40% or more this year",
        "metric": "export_share",
        "target": 40,
        "direction": "at_least",
        "by": "2027-03-31",
    }
    dso = {
        "name": "DSO under 45 days by 31 Mar",
        "metric": "dso",
        "target": 42,
        "direction": "at_most",
        "by": "2027-03-31",
    }
    gw = FakeGateway(
        [
            _ch(taken, "put", "goal", "export_share_40", goal, words),
            # code already read this goal from the document: the model's draft of it is dropped
            _ch(taken, "put", "goal", "dso_under_45", dso, "Target: at most 42 days"),
        ]
    )
    imp = upload(bm, settings, "Our pricing note.md", note.encode(), gateway=gw)
    (row,) = [x for x in rows(imp) if x["kind"] == "add"]
    assert row["act"]["changes"][0]["body"]["target"] == "0.4"
    assert row["ref"] != taken
    dso_rows = [
        x
        for x in rows(imp)
        for c in x["act"].get("changes") or []
        if c["key"] == "dso_under_45" and x["kind"] != "rename"  # #178: its name follows
    ]
    assert len(dso_rows) == 1 and dso_rows[0]["quote"] is None  # code's row, not the model's
