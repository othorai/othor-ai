# SPDX-License-Identifier: Apache-2.0
"""#206 in the chat: "at least ₹5 Cr every month" is a monthly goal on its own record, the
yearly goal stays (never replaced unless named), and the same pace is spotted by code."""

from __future__ import annotations

import datetime as dt

from othor.chat.goals import REPLACE, period_from_words
from othor.home import changes as hc
from othor.ontology import goal_targets as gt
from othor.ontology.goal_suggest import goal_key

YEAR = {
    "name": "Net revenue",
    "metric": "net_revenue",
    "target": "600000000",
    "direction": "at_least",
    "by": "2027-03-31",
    "aggregate": "fiscal_year_total",
}
MONTH = {**YEAR, "target": "50000000", "aggregate": "value", "period": "month"}


def test_the_period_is_read_from_the_owners_words() -> None:
    assert period_from_words("Net revenue of at least ₹5 Cr every month") == "month"
    assert period_from_words("₹15 Cr each quarter") == "quarter"
    assert period_from_words("monthly revenue above 5 Cr") == "month"
    assert period_from_words("at least ₹60 Cr for the year to 31 Mar 2027") is None
    assert REPLACE.search("Change the goal to net revenue of at least ₹60 Cr")
    assert not REPLACE.search("Net revenue of at least ₹5 Cr every month")


def test_a_monthly_goal_has_its_own_key() -> None:
    by = dt.date(2027, 3, 31)
    assert goal_key("net_revenue", by) == "net_revenue_by_2027_03_31"
    assert goal_key("net_revenue", by, "month") == "net_revenue_each_month_by_2027_03_31"


def test_the_record_line_says_each_month() -> None:
    names = {"net_revenue": "Net revenue"}
    assert (
        gt.goal_text(MONTH, "inr", names) == "Net revenue at least ₹5 Cr each month to 31 Mar 2027"
    )
    assert gt.goal_text(YEAR, "inr", names).endswith("for the year to 31 Mar 2027")


def test_same_pace_is_spotted_by_code() -> None:
    assert gt.same_pace(MONTH, [YEAR], "inr") == YEAR
    assert gt.same_pace({**MONTH, "target": "40000000"}, [YEAR], "inr") is None
    assert gt.same_pace({**MONTH, "period": "quarter", "target": "150000000"}, [YEAR], "inr")
    line = gt.same_pace_line(MONTH, YEAR, "inr")
    assert line == (
        "₹5 Cr each month is the same pace as your ₹60 Cr goal for the year, so this checks it "
        "month by month; your yearly goal stays."
    )


def test_the_change_chat_never_lands_a_monthly_goal_on_the_yearly_one(staples) -> None:  # type: ignore[no-untyped-def]
    said = "Net revenue of at least ₹5 Cr every month"
    raw = {
        "op": "put",
        "type": "goal",
        "key": "net_revenue_by_2027_03_31",  # the model reused the yearly goal's key
        "body_json": (
            '{"name": "Net revenue", "metric": "net_revenue", "target": "50000000", '
            '"direction": "at_least", "by": "2027-03-31", "aggregate": "fiscal_year_total"}'
        ),
    }
    today = dt.date(2026, 11, 30)
    with staples.session() as s:
        inputs = hc.model_inputs(s, said, "page", today)
        d = hc.check(s, {"change": raw, "reply": ""}, inputs, said, today)
    assert d.change is not None
    assert d.change["key"] == "net_revenue_each_month_by_2027_03_31"
    assert d.change["body"]["period"] == "month" and d.change["body"]["aggregate"] == "value"


def test_a_new_goal_takes_the_key_code_gives_it(staples) -> None:  # type: ignore[no-untyped-def]
    """0.43.1 (eval 19/73): the live model named a new monthly goal "net_revenue_monthly"; code
    keys a new goal as every goal is keyed (`goal_key`), so one goal is never two records."""
    said = "Net revenue of at least ₹5 Cr every month"
    raw = {
        "op": "put",
        "type": "goal",
        "key": "net_revenue_monthly",
        "body_json": (
            '{"name": "Net revenue every month", "metric": "net_revenue", "target": 50000000, '
            '"direction": "at_least", "by": "2027-03-31", "aggregate": "value", '
            '"period": "month"}'
        ),
    }
    today = dt.date(2026, 11, 30)
    with staples.session() as s:
        inputs = hc.model_inputs(s, said, "page", today)
        d = hc.check(s, {"change": raw, "reply": ""}, inputs, said, today)
    assert d.change is not None
    assert d.change["key"] == "net_revenue_each_month_by_2027_03_31"
    assert d.change["body"]["period"] == "month"


def test_a_pair_takes_the_key_code_gives_it(staples) -> None:  # type: ignore[no-untyped-def]
    """0.43.1 (eval 22/71): a pair rule is keyed `pair_<a>_<b>` by code, as Home's suggested
    pairs are, whatever key the model wrote, so the same pair is never two rules."""
    said = "New customers moves with net revenue."
    raw = {
        "op": "put",
        "type": "rule",
        "key": "new_customers_with_net_revenue",
        "body_json": (
            '{"kind": "pair", "text": "New customers moves with net revenue.", '
            '"over": ["new_customers", "net_revenue"], "relation": "together"}'
        ),
    }
    today = dt.date(2026, 11, 30)
    with staples.session() as s:
        inputs = hc.model_inputs(s, said, "page", today)
        d = hc.check(s, {"change": raw, "reply": ""}, inputs, said, today)
    assert d.change is not None
    assert d.change["key"] == "pair_new_customers_net_revenue"
