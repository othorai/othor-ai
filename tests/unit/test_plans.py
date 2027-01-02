# SPDX-License-Identifier: Apache-2.0
"""The hosted plans (othor.plans, owner 16 Dec 2026): one table for the app and the website,
billing by group, names with their group, users and tokens on the ladder, the trial and Free."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest

from othor import plans

ON = SimpleNamespace(billing="plans")
OFF = SimpleNamespace(billing="")


def _co(plan: str | None, numbers: int | None = None, **kw: object) -> SimpleNamespace:
    base = {"plan": plan, "plan_numbers": numbers, "plan_until": None, "trial_ends_at": None}
    return SimpleNamespace(**{**base, **kw})


@pytest.mark.parametrize(
    ("count", "group"),
    [(1, 100), (90, 100), (100, 100), (101, 400), (142, 400), (312, 400), (401, 1000),
     (3000, 3000), (3001, 10000), (50000, 10000)],
)  # fmt: skip
def test_a_company_pays_for_the_smallest_group_that_covers_it(count: int, group: int) -> None:
    assert plans.group(count) == group


def test_names_carry_the_group() -> None:
    assert plans.name("growth", 142) == "Growth 400"
    assert plans.name("scale", 100) == "Scale 100"
    assert plans.name("growth", 1000) == "Growth 1,000"
    assert plans.name("free", 20) == "Free"
    assert plans.name("enterprise") == "Enterprise"


def test_users_and_tokens_follow_the_group() -> None:
    # a paid plan takes any number of users (owner, 23 Dec 2026); tokens follow the group
    assert [plans.users("growth", g) for g in plans.GROUPS] == [None] * 5
    assert [plans.users("scale", g) for g in plans.GROUPS] == [None] * 5
    assert plans.tokens("growth", 142) == 1_000_000
    assert plans.tokens("scale", 10000) == 20_000_000
    assert plans.users("free", 20) == 1 and plans.tokens("free", 20) == 50_000
    assert plans.users("enterprise", 0) is None and plans.tokens("enterprise", 0) is None


def test_prices_per_user_by_group_in_rupees_and_dollars() -> None:
    """Owner, 23 Dec 2026: a user a month by the group; Scale = 1.5 × Growth; INR = USD × 100;
    a plan's price = one user's × its users; yearly = 10 × monthly."""
    growth = ["5.00", "10.00", "12.50", "15.00", "25.00"]
    scale = ["7.50", "15.00", "18.75", "22.50", "37.50"]
    assert [plans.per_user("growth", g, "usd") for g in plans.GROUPS] == [
        Decimal(x) for x in growth
    ]
    assert [plans.per_user("scale", g, "usd") for g in plans.GROUPS] == [Decimal(x) for x in scale]
    for g in (*plans.GROUPS, 1, 142, 6000):
        for cur in ("inr", "usd"):
            gu = plans.per_user("growth", g, cur)
            assert plans.per_user("scale", g, cur) == gu * Decimal("1.5")
            assert plans.per_user("growth", g, cur, "yearly") == gu * 10
        assert plans.per_user("growth", g, "inr") == plans.per_user("growth", g, "usd") * 100
    assert plans.per_user("growth", 1000, "inr") == Decimal(1250)
    assert plans.per_user("growth", 142, "inr") == Decimal(1000)
    assert plans.price("growth", 1000, "usd", "monthly", users=3) == Decimal("37.50")
    assert plans.price("scale", 400, "inr", "yearly", users=12) == Decimal(180000)
    assert plans.price("growth", 100, "usd", "monthly", users=0) == Decimal("5.00")
    assert plans.price("free", 20, "inr", "yearly", users=9) == 0
    # dollars always to the cent, rupees whole, by the one formatter
    assert plans.money(Decimal(100000), "inr") == "₹1,00,000"
    assert plans.money(plans.per_user("growth", 1000, "usd"), "usd") == "$12.50"
    assert plans.money(plans.per_user("growth", 100, "usd"), "usd") == "$5.00"
    assert plans.money(plans.per_user("growth", 1000, "inr"), "inr") == "₹1,250"
    assert plans.money(Decimal(0), "usd", 0) == "$0"


def test_billing_off_every_company_is_enterprise_and_the_licence_decides() -> None:
    c = _co("free", 20)
    assert plans.of(c, OFF).plan == "enterprise"
    assert plans.allows(c, "forecasts", OFF) and plans.allows(c, "mcp", OFF)
    assert plans.user_cap(c, OFF) is None and plans.token_cap(c, OFF) is None


def test_features_by_plan() -> None:
    free, growth, scale = _co("free"), _co("growth", 400), _co("scale", 100)
    assert not plans.allows(free, "forecasts", ON) and plans.allows(free, "api_sources", ON)
    assert plans.allows(growth, "forecasts", ON) and plans.allows(growth, "members", ON)
    assert not plans.allows(growth, "mcp", ON) and not plans.allows(growth, "outside_signals", ON)
    assert plans.allows(scale, "mcp", ON) and plans.allows(scale, "outside_signals", ON)
    assert plans.allows(_co(None), "mcp", ON)  # no plan set: Enterprise, nothing taken away
    assert plans.first_plan("forecasts") == "growth" and plans.first_plan("mcp") == "scale"


def test_trial_then_free_with_nothing_but_the_plan_changed() -> None:
    now = dt.datetime(2026, 12, 16, tzinfo=dt.UTC)
    c = _co(None, trial_ends_at=now + dt.timedelta(days=14))
    plans.start_trial(c, now, 14)
    pl = plans.of(c, ON)
    assert pl.name == "Scale 100" and pl.trial and plans.user_cap(c, ON) == 1  # one person
    before = plans.to_free(c)
    assert before["plan"] == "scale" and plans.of(c, ON).name == "Free"
    assert plans.user_cap(c, ON) == 1 and plans.token_cap(c, ON) == 50_000


def test_a_plan_given_until_a_day_is_free_after_it() -> None:
    end = dt.datetime(2027, 1, 31, 18, 30, tzinfo=dt.UTC)
    c = _co("growth", 400, plan_until=end)
    day = dt.timedelta(days=1)
    assert plans.of(c, ON, end - day).name == "Growth 400"
    after = plans.of(c, ON, end)
    assert (after.plan, after.numbers, after.until) == ("free", plans.FREE_NUMBERS, None)
    # SQLite gives the time without a zone; every check reads the same plan
    past = _co("scale", 1000, plan_until=dt.datetime(2026, 1, 1))
    assert plans.of(past, ON).plan == "free"
    assert not plans.allows(past, "mcp", ON) and not plans.allows(past, "forecasts", ON)
    assert plans.user_cap(past, ON) == 1 and plans.ai_cap(past, ON) == plans.FREE_TOKENS
    assert plans.of(past, OFF).plan == "enterprise"  # a self-hosted copy has no plans
    # no end (bought, or given for good): it stays; a trial ends by its own job
    assert plans.of(_co("growth", 400), ON, end + day).name == "Growth 400"
    trial = _co("scale", 100, plan_until=end, trial_ends_at=end)
    assert plans.of(trial, ON, end + day).trial


def test_current_companies_get_growth_400_until_31_january() -> None:
    assert plans.GRANT_PLAN == "growth" and plans.GRANT_NUMBERS == 400
    assert plans.GRANT_UNTIL.date() == dt.date(2027, 1, 31)


def test_numbers_watched_counts_each_number_once_per_part() -> None:
    """Owner, 17 Dec 2026: metrics × parts. A number not split is one; split by 3 regions it is 3
    (the total isn't counted again); split two ways it is the parts of both; grains are one
    number; only each split's latest parts count."""
    import datetime as dt
    from decimal import Decimal

    from othor import figures
    from othor.engine.store import Point

    d1, d2 = dt.date(2026, 10, 26), dt.date(2026, 11, 2)

    def pt(m, b="", v=None, d=d2, g="week"):
        return Point(m, g, b, v, d, Decimal(1))

    points = [
        pt("cash"), pt("cash", g="month"),
        pt("revenue"), *[pt("revenue", "region", r) for r in ("N", "S", "E")],
        *[pt("revenue", "plant", p) for p in ("A", "B")],
        pt("orders", "customer", "Old", d=d1), pt("orders", "customer", "New"),
    ]  # fmt: skip
    assert figures.numbers_watched(points) == 1 + 5 + 1


def test_suggested_plan_follows_numbers_and_features() -> None:
    assert plans.suggest(324, ()) == (plans.GROWTH, 400)
    assert plans.suggest(90, ("mcp",)) == (plans.SCALE, 100)
    assert plans.suggest(5000, ()) == (plans.GROWTH, 10000)
    assert plans.suggest(10001, ())[0] == plans.ENTERPRISE
