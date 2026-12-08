# SPDX-License-Identifier: Apache-2.0
"""0.43 section 6a (tester #8, eval 27/76): a new number's draft says which way is good and when
its first figure comes, and offers to remove the broken number it overlaps in the same draft."""

from __future__ import annotations

import datetime as dt
import json

from othor.chat import changes
from othor.chat import service as chat
from othor.ontology import service
from tests.unit.chat.fakes import Scripted

TODAY = dt.date(2026, 11, 30)
SHARE = {
    "op": "put",
    "type": "metric",
    "key": "gross_margin_share",
    "body_json": json.dumps(
        {
            "name": "Gross margin share",
            "unit": "percent",
            "good_when": "up",
            "description": "Net revenue less cost of goods sold, as a share of net revenue",
            "formula": {
                "op": "/",
                "args": [
                    {
                        "op": "-",
                        "args": [
                            {"metric": "net_revenue", "missing": "zero"},
                            {"metric": "cogs", "missing": "zero"},
                        ],
                    },
                    {"metric": "net_revenue", "missing": "zero"},
                ],
            },
        }
    ),
}


def test_a_new_number_has_its_direction_first_figure_and_replaces_the_red_one(staples) -> None:  # type: ignore[no-untyped-def]
    gw = Scripted({"changes": [SHARE], "reply": "Added it, it's now live.", "clarify": None})
    with staples.session() as s:
        company = staples.company(s)
        t = chat.thread(s, "ontology:metric:cogs_margin")
        line = "Add a gross margin share built from Cost of goods sold and Net revenue"
        m = changes.draft(s, gw, company, t, line, actor="o", today=TODAY)
        assert m is not None
        items = m.proposal["items"]
        new, gone = items
        assert new["text"] == "Add · Numbers"
        assert "Good when it goes up." in new["lines"]
        assert "Its first figure comes after tonight's run." in new["lines"]
        assert new["change"]["body"]["good_when"] == "up"
        assert changes.direction_line({}).startswith("Which way is good isn't set yet")
        assert gone["text"] == "Remove · Numbers"
        assert gone["before"] == "Cost of goods sold and gross margin"
        assert gone["change"] == {
            "op": "retire",
            "type": "metric",
            "key": "cogs_margin",
            "body": None,
        }
        assert "now live" not in m.text and m.text == "Here are the 2 changes I'd make."
        changes.apply(s, company, t, actor="o", today=TODAY)
        keys = {r.key for r in service.active(s, ["metric"])}
        assert "gross_margin_share" in keys and "cogs_margin" not in keys


def _formula(key: str, name: str, op: str, a: str, b: str) -> dict[str, object]:
    body = {
        "name": name,
        "good_when": "up",
        "formula": {"op": op, "args": [{"metric": a, "missing": "zero"}, {"metric": b}]},
    }
    return {"op": "put", "type": "metric", "key": key, "body_json": json.dumps(body)}


def test_a_missing_part_is_drafted_beside_and_a_share_is_a_percent(staples) -> None:  # type: ignore[no-untyped-def]
    """0.43.1 (eval 76): Gross profit drafted beside the share built from it; a new number
    without a unit takes one from its formula by code: a difference of rupees is rupees, one
    number over another of the same unit is a percent (never "₹0.35")."""
    gp = _formula("gross_profit", "Gross profit", "-", "net_revenue", "cogs")
    share = _formula("gross_margin_share", "Gross margin share", "/", "gross_profit", "net_revenue")
    gw = Scripted({"changes": [gp, share], "reply": "", "clarify": None})
    with staples.session() as s:
        t = chat.thread(s, "ontology:metric:cogs_margin")
        line = "Add a gross margin share built from Cost of goods sold and Gross profit"
        m = changes.draft(s, gw, staples.company(s), t, line, actor="o", today=TODAY)
        assert m is not None
        got = {i["change"]["key"]: i["change"] for i in m.proposal["items"]}
        assert list(got) == ["gross_profit", "gross_margin_share", "cogs_margin"]
        assert got["gross_profit"]["body"]["unit"] == "inr"
        assert got["gross_margin_share"]["body"]["unit"] == "percent"
        assert got["cogs_margin"]["op"] == "retire"
