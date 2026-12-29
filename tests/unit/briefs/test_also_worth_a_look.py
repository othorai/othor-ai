# SPDX-License-Identifier: Apache-2.0
"""Brief rules 18 (0.61.0, owner 18 Dec 2026): "Also worth a look", after the ranked items, for
what the ranking leaves out: a two-systems finding waiting to be confirmed (Check this) and what
Sweep › Also found lists (no money linked); at most three, never the lead, numbered after the
items; absent under rules 17 (old nights replay as made). Chart A (#434): a two-systems
finding's records by days waiting, the not-yet-due ones grey before the dashed limit."""

from __future__ import annotations

import datetime as dt
import json

from othor.briefs import also, rules, step

DAY = dt.date(2026, 11, 1)

CROSS = {
    "fingerprint": "fp-cross",
    "detector": "cross_source",
    "metric": "dispatch_invoice",
    "status": "open",
    "state": "needs_confirmation",
    "change": "New",
    "money": "1000000.00",
    "slots": {
        "count": 3,
        "lag_days": 30,
        "noun": "orders",
        "checked": 3,
        "left": "dispatches in sales_dw",
        "right": "invoices in erp_db",
        "left_source": "sales_dw",
        "right_source": "erp_db",
        "right_table": "invoices",
    },
    "text": {
        "label": "Cross-source contradiction",
        "title": "3 orders have no invoice",
        "line": "L",
    },
    "evidence": [
        {"key": "A1", "date": "2026-09-20", "value": "200000.00", "days": 41},
        {"key": "A2", "date": "2026-09-01", "value": "300000.00", "days": 60},
        {"key": "A3", "date": "2026-08-30", "value": "500000.00", "days": 62},
    ],
}
LEAD = {
    "detector": "lead_lag",
    "series": ["a", "b"],
    "metric": "b",
    "reason": "below materiality",
    "q_value": "0.001",
    "slots": {"leader": "a", "follower": "b", "lag_weeks": 2},
    "params": {"max_lag_weeks": 8},
}
SPEC = {
    "metrics": {"a": {"name": "Trade promotion"}, "b": {"name": "Order value"}},
    "sources": {"sales_dw": {"kind": "postgresql"}, "erp_db": {"kind": "mysql"}},
}
PROBES = {
    "sales_dw": {
        "keys": [
            {"key": "dispatch_invoice", "side": "left_recent",
             "rows": [["B1", "2026-10-20"], ["B2", "2026-10-25"], ["B3", "2026-10-28"]]},
        ]
    },
    "erp_db": {"keys": [{"key": "dispatch_invoice", "side": "right", "rows": ["B3", "Z9"]}]},
}  # fmt: skip


def _items(findings, results=(), probes=None, start=5):
    return also.items(
        SPEC, {"scope": {}}, DAY, findings, [],
        {"results": list(results), "probes": probes or PROBES}, start,
    )  # fmt: skip


def test_a_two_systems_finding_waiting_to_be_confirmed_is_a_card_after_the_items():
    (it,) = _items([CROSS])
    assert it["kind"] == "confirm" and it["state"] == "needs_confirmation"
    assert it["rank"] == 5 and it["fingerprint"] == "fp-cross"
    # 0.53: each source in a sentence, never its key
    assert "the sales database" in it["title"] and "the ERP" in it["title"], it["title"]
    for text in (it["title"], it["line"], it["label"]):
        assert "sales_dw" not in text and "erp_db" not in text


def test_a_lead_with_no_money_is_a_card_with_its_chart():
    (it,) = _items([], [LEAD])
    assert it["kind"] == "nomoney" and it["money"] == "No money linked"
    assert it["title"] == "Trade promotion moves about 2 weeks before order value"


def test_never_more_than_three_and_confirm_first():
    many = [dict(CROSS, fingerprint=f"c{i}") for i in range(2)]
    leads = [dict(LEAD, series=[f"a{i}", "b"]) for i in range(3)]
    got = _items(many, leads)
    assert len(got) == also.MAX == 3
    assert [g["kind"] for g in got] == ["confirm", "confirm", "nomoney"]
    assert [g["rank"] for g in got] == [5, 6, 7]


def test_a_closed_or_confirmed_finding_and_a_finding_with_money_are_not_cards():
    assert _items([dict(CROSS, status="resolved")]) == []
    assert _items([dict(CROSS, state="measured")]) == []


def test_chart_a_bands_the_overdue_records_with_the_not_yet_due_ones_grey():
    (it,) = _items([CROSS])
    c = json.loads(it["chart"])
    cats = c["categories"]
    keys = [x["key"] for x in cats]
    assert keys == ["0–29 d", "30–44 d", "45–59 d", "60–74 d"]  # empty bands at the end dropped
    assert [float(x["value"]) for x in cats] == [2, 1, 0, 2]  # B3 has an invoice: not counted
    assert cats[0]["role"] == "muted" and cats[1]["role"] == "negative"
    assert cats[2].get("label") is None
    assert cats[1]["label"].startswith("1 · ") and cats[3]["label"].startswith("2 · ")
    (vline,) = c["annotations"]
    assert vline["at"] == "30–44 d" and "30-day limit" in vline["label"]


def test_chart_a_keeps_the_stored_chart_when_the_probe_or_evidence_is_incomplete():
    assert also.waiting_chart(CROSS, {"results": [], "probes": {}}) is None
    short = dict(CROSS, slots=dict(CROSS["slots"], count=40))
    assert also.waiting_chart(short, {"results": [], "probes": PROBES}) is None


def _make(monkeypatch, version):
    monkeypatch.setattr(step, "assemble", lambda spec, v, **kw: {"quiet": False, "items": [
        {"rank": 1, "fingerprint": "f1"}], "title": "T"})  # fmt: skip
    ctx = {
        "briefs": [{"id": "b1", "number": 1, "scope": {}}],
        "also_inputs": {"results": [LEAD], "probes": PROBES},
    }
    with rules.brief_rules(version):
        return step.make(SPEC, DAY, ctx, [dict(CROSS)], [], {}, [], {})


def test_rules_18_adds_the_part_and_rules_17_keeps_the_issue_as_made(monkeypatch):
    (new,) = [i["issue"] for i in _make(monkeypatch, "18")["issues"]]
    assert [i["kind"] for i in new["also_items"]] == ["confirm", "nomoney"]
    assert [i["rank"] for i in new["also_items"]] == [2, 3]  # after the one item, never the lead
    assert new["items"] == [{"rank": 1, "fingerprint": "f1"}]
    (old,) = [i["issue"] for i in _make(monkeypatch, "17")["issues"]]
    assert "also_items" not in old
