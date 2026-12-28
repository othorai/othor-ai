# SPDX-License-Identifier: Apache-2.0
"""0.61.17: the names the chat works from are the viewer's own: a member's chat is given, and can
offer as choices, only the numbers and goals of their part, and no table names."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from typing import Any

import pytest

from othor.chat import turn as T
from othor.core import viewing
from othor.tools import Ctx

SALES = {"areas": ["Sales"], "metrics": None, "only": {}, "company_totals": True}
SPEC: dict[str, Any] = {
    "breakdowns": {"region": {"name": "Region"}},
    "metrics": {
        "net_revenue": {"name": "Net revenue", "area": "Sales", "breakdowns": ["region"]},
        "order_book": {"name": "Order book", "area": "Sales"},
        "payroll_cost": {"name": "Payroll cost", "area": "People"},
    },
    "forecast": {
        "goals": [
            {"key": "revenue_fy27", "metric": "net_revenue", "by": "2027-03-31"},
            {"key": "payroll_cap", "metric": "payroll_cost", "by": "2027-03-31"},
        ]
    },
    "read": {"a": {"table": "hr.payroll"}, "b": {"table": "sales.invoices"}},
}


@pytest.fixture
def ctx(monkeypatch: pytest.MonkeyPatch) -> Ctx:
    monkeypatch.setattr("othor.tools.read._rd", lambda c: SimpleNamespace(spec=SPEC))
    company = SimpleNamespace(fiscal_year_start_month=4)
    return Ctx(None, None, company, dt.date(2026, 11, 1))  # type: ignore[arg-type]


def test_an_admin_has_the_whole_company(ctx: Ctx) -> None:
    pk = T.pack(ctx)
    assert [n["key"] for n in pk["numbers"]] == ["net_revenue", "order_book", "payroll_cost"]
    assert [g["key"] for g in pk["goals"]] == ["revenue_fy27", "payroll_cap"]
    assert pk["tables"] == ["hr.payroll", "sales.invoices"]


def test_a_member_has_their_part_only(ctx: Ctx) -> None:
    with viewing.as_view(viewing.View(SALES)):
        pk = T.pack(ctx)
    assert [n["key"] for n in pk["numbers"]] == ["net_revenue", "order_book"]
    assert [g["key"] for g in pk["goals"]] == ["revenue_fy27"]
    assert pk["tables"] == []
    assert "ayroll" not in str(pk)


def test_a_question_back_offers_only_their_numbers(ctx: Ctx) -> None:
    """A choice the model names from outside the part is not a choice."""
    out = {
        "step": "clarify",
        "question": "Which number do you mean?",
        "choices": ["net_revenue", "payroll_cost", "order_book"],
    }
    with viewing.as_view(viewing.View(SALES)):
        t, why = T._finish(out, T.Slots(), [], "how are we doing", set(), {}, False, ctx)
    assert t is not None, why
    assert "Payroll" not in str(t) and "Net revenue" in str(t)
