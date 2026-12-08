# SPDX-License-Identifier: Apache-2.0
"""#209 #225: a red number waiting on a link (order_items has no date; orders has one) is
drafted by code as a join and the number through it, with the match share counted by code;
Apply makes it a number like any other."""

from __future__ import annotations

import datetime as dt

from othor.chat import changes, joins
from othor.chat import service as chat
from othor.ontology import service
from othor.ontology.compiler.catalog import load_catalog

LINE = "Join order_items to orders on order_id, using order_date"


def test_the_link_a_red_number_waits_for(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        j = joins.plan_for(s, "cogs_margin")
    assert j == joins.Join(
        "neondb", "order_items", "orders", (("order_id", "order_id"),), "order_date", "line_cogs"
    )
    assert joins.need_words(j) == "Needs orders linked"
    assert "order date" in joins.plain_need("Cost of goods sold and gross margin", j)
    assert ".," not in joins.plain_need("X", j)


def test_the_owners_line_is_read_by_code(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        cat = load_catalog(s)
        j = joins.from_line(cat, LINE)
        assert j is not None and (j.fact, j.joined, j.on, j.date) == (
            "order_items",
            "orders",
            (("order_id", "order_id"),),
            "order_date",
        )
        assert joins.from_line(cat, "net revenue moves with expenses") is None
        assert joins.from_line(cat, "join order_items to orders on contact_email") is not None


def test_the_share_line_is_code_counted() -> None:
    j = joins.Join("neondb", "order_items", "orders", (("order_id", "order_id"),), "order_date")
    assert joins.share_line(j, (94, 100)) == (
        "94% of the order ids in order_items are in orders (94 of 100)."
    )
    assert "tonight" in joins.share_line(j, None)


def test_the_chat_drafts_the_join_and_apply_turns_the_number_normal(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        company = staples.company(s)
        t = chat.thread(s, "ontology:metric:cogs_margin")
        m = changes.draft(
            s,
            None,  # no model needed: the link is read by code
            company,
            t,
            LINE,
            actor="owner-1",
            today=dt.date(2026, 11, 30),
            share=lambda j: (47, 50),
        )
        assert m is not None
        items = m.proposal["items"]
        kinds = [i["change"]["type"] for i in items]
        assert kinds == ["rule", "metric"]
        assert "94% of the order ids in order_items are in orders (47 of 50)." in items[0]["lines"]
        assert items[1]["needs"] == ["join_order_items_orders"]
        assert all(i["status"] == "pick" for i in items), [i["effect"] for i in items]
        assert "is now" not in m.text and m.text.startswith("Here are the 2 changes")
        n = service.current_number(s)
        done = changes.apply(s, company, t, actor="owner-1", today=dt.date(2026, 11, 30))
        assert done is not None and done.proposal["version"] == n + 1
        rec = next(r for r in service.active(s, ["metric"]) if r.key == "cogs_margin")
        assert rec.body["status"] == "active" and rec.body["date"] == "orders.order_date"
        assert "needs" not in rec.body
        rule = next(r for r in service.active(s, ["rule"]) if r.key == "join_order_items_orders")
        assert rule.body["on"] == [["order_id", "order_id"]]


def test_the_red_numbers_panel_says_what_it_needs_plainly(staples) -> None:  # type: ignore[no-untyped-def]
    """#225 #226 #227: "Needs orders linked", Link to orders, the link ranked first under Where
    it could come from (orders.order_date), no roadmap line, the sentence said once, the
    technical words behind How this was worked out."""
    from othor.web.ontology_view import RunData, needs_source

    with staples.session() as s:
        rec = next(r for r in service.active(s, ["metric"]) if r.key == "cogs_margin")
        got = needs_source(s, RunData(None, {}), rec, {})
    assert got["need_chip"] == "Needs orders linked"
    assert got["link"] == {"label": "Link to orders", "metric": "cogs_margin"}
    assert got["sources"][0]["found"] == "orders.order_date, linked on order_id"
    assert not any("CRM" in r["found"] or "later release" in r["found"] for r in got["sources"])
    assert not any("campaigns.end_date" in r["found"] for r in got["sources"])  # not relevant
    assert "order_items" not in got["plain_need"] and ".," not in got["plain_need"]
    assert "order_items holds line COGS" in got["worked_out"]
