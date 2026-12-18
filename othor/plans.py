# SPDX-License-Identifier: Apache-2.0
"""The hosted plans, one table read by the app and the website (owner, 16 Dec 2026; plan
docs/plans/app-plans-billing.md, release 1).

Free · Growth · Scale · Enterprise. A paid plan is bought for a group of numbers watched (100,
400, 1,000, 3,000 or 10,000): a company pays for the smallest group that covers its count, and its
users and AI tokens a month follow the group (×1, 2, 4, 10, 20 of the plan's own at 100). A paid
plan is named with its group ("Growth 400"), made here only (`name`). A feature is on a plan, not
a group: `allows(company, feature)`.

Plans apply only where billing is on (`OTHOR_BILLING`, othor.ai). Without it (every self-hosted
copy) every company is on Enterprise and only the install's licence decides, exactly as before
(non-negotiable 7).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

FREE, GROWTH, SCALE, ENTERPRISE = "free", "growth", "scale", "enterprise"
PLANS = (FREE, GROWTH, SCALE, ENTERPRISE)
PAID = (GROWTH, SCALE)
# the words, one place each (owner, 16 Dec 2026: a rename is one line)
PLAN_WORDS = {FREE: "Free", GROWTH: "Growth", SCALE: "Scale", ENTERPRISE: "Enterprise"}

GROUPS = (100, 400, 1000, 3000, 10000)  # what a paid plan is bought for (the site's slider stops)
GROUP_TIMES = (1, 2, 4, 10, 20)  # users and tokens at each group, times the plan's own at 100
RATE_USD = {GROWTH: Decimal("0.25"), SCALE: Decimal("0.30")}  # a number a month
BASE = {GROWTH: (5, 500_000), SCALE: (20, 1_000_000)}  # users, AI tokens a month at 100
USERS_AT: dict[str, list[int]] = {p: [u * k for k in GROUP_TIMES] for p, (u, _t) in BASE.items()}
TOKENS_AT: dict[str, list[int]] = {p: [t * k for k in GROUP_TIMES] for p, (_u, t) in BASE.items()}
FREE_USERS = 1
FREE_TOKENS = 50_000
FREE_NUMBERS = 20  # Free watches the top 20
INR_PER_USD = 100  # the rupee price is the dollar price × 100, GST on top
MONTHS_CHARGED_PER_YEAR = 10  # yearly = 10 × monthly, "2 months free"
TRIAL_PLAN = SCALE  # a new company: Scale 100 for 14 days, then Free (owner, 16 Dec 2026)
TRIAL_NUMBERS = 100
TRIAL_DAYS = 14
# the companies there before plans: Growth until this day, then the owner decides (16 Dec 2026)
GRANT_PLAN = GROWTH
GRANT_NUMBERS = 400
# to the end of 31 Jan in India (the companies so far); a page shows the last day it covers
GRANT_UNTIL = dt.datetime(2027, 1, 31, 18, 30, tzinfo=dt.UTC)

# each plan in words, on the website's cards and the app's Billing & plans: its line and what it
# adds to the plan before it (the users and tokens lines are made from the numbers)
LINES = {
    FREE: "The brief and the Sweep for your top 20 numbers.",
    GROWTH: "Forecasts, Data Spy and dashboards for your teams.",
    SCALE: "Everything in Growth, with outside signals and MCP for AI.",
    ENTERPRISE: "More users, several companies, or on your own servers.",
}
ADDS = {
    GROWTH: ["Forecasts and the Weekly Digest", "Data Spy, Look back and Dashboards"],
    SCALE: ["External Signals", "MCP for AI: your numbers in the AI you already use"],
}
SUPPORT = {GROWTH: "Email and phone support", SCALE: "Priority email and phone support"}

# the Enterprise Edition features each plan adds (licence names, othor_ee)
_ADDS = {
    FREE: frozenset({"api_sources"}),
    GROWTH: frozenset({"forecasts", "plain_facts", "data_spy", "look_back", "discover", "members"}),
    SCALE: frozenset({"outside_signals", "mcp"}),
}
FEATURES: dict[str, frozenset[str]] = {
    FREE: _ADDS[FREE],
    GROWTH: _ADDS[FREE] | _ADDS[GROWTH],
    SCALE: _ADDS[FREE] | _ADDS[GROWTH] | _ADDS[SCALE],
}


def first_plan(feature: str) -> str:
    """The first plan a feature is on (a lock reads "On Growth")."""
    for p in (FREE, GROWTH, SCALE):
        if feature in FEATURES[p]:
            return p
    return ENTERPRISE


@dataclass(frozen=True)
class Plan:
    """A company's plan as it applies now."""

    plan: str  # free · growth · scale · enterprise
    numbers: int  # the group bought (Free: its top 20; Enterprise: 0, no limit)
    trial: bool = False
    until: dt.datetime | None = None  # a trial's or a grant's end

    @property
    def name(self) -> str:
        return name(self.plan, self.numbers)


def billing_on(settings: Any = None) -> bool:
    """Plans apply (othor.ai): `OTHOR_BILLING` set. Without settings: the app's (the ones its
    plug-ins loaded with)."""
    if settings is None:
        from othor.core import plugins

        settings = plugins.settings()
    return bool(getattr(settings, "billing", ""))


def group(count: int) -> int:
    """The smallest group that covers a count (90 → 100, 142 → 400, 401 → 1,000); above the
    last, the last (more is Enterprise's)."""
    return next((g for g in GROUPS if count <= g), GROUPS[-1])


def _at(numbers: int) -> int:
    return GROUPS.index(group(numbers))


def name(plan: str, numbers: int = 0) -> str:
    """A plan's name, with its group when paid: "Growth 400", "Scale 1,000", "Free"."""
    from othor.core.numbers import N

    word = PLAN_WORDS[plan]
    if plan not in PAID:
        return word
    return f"{word} {N.show(N.count(group(numbers)))}"


def users(plan: str, numbers: int) -> int | None:
    """The users a plan allows at its group (None: no limit)."""
    if plan == FREE:
        return FREE_USERS
    if plan in PAID:
        return USERS_AT[plan][_at(numbers)]
    return None


def tokens(plan: str, numbers: int) -> int | None:
    """The AI tokens a month a plan includes at its group (None: the install's own setting)."""
    if plan == FREE:
        return FREE_TOKENS
    if plan in PAID:
        return TOKENS_AT[plan][_at(numbers)]
    return None


def rate(plan: str, cur: str, cycle: str = "monthly") -> Decimal:
    """What one number costs on a paid plan: a month, or a year when yearly."""
    r = RATE_USD[plan] * (INR_PER_USD if cur == "inr" else 1)
    return r * (MONTHS_CHARGED_PER_YEAR if cycle == "yearly" else 1)


def price(plan: str, numbers: int, cur: str, cycle: str) -> Decimal:
    """A plan's price for the group that covers `numbers`: a month, or a year (Free: 0)."""
    if plan not in PAID:
        return Decimal(0)
    return (rate(plan, cur, cycle) * group(numbers)).quantize(Decimal(1))


CURRENCY = {"inr": "INR", "usd": "USD"}


def money(amount: Decimal, cur: str) -> str:
    """A price in full, by the one formatter: "₹1,00,000", "$100"."""
    from othor.core.numbers import N, Value

    return N.show(Value(Decimal(amount), "money", currency=CURRENCY[cur]), scale="plain")


def of(company: Any, settings: Any, now: dt.datetime | None = None) -> Plan:
    """The plan that applies to a company now. Billing off: Enterprise (the licence decides)."""
    if not billing_on(settings):
        return Plan(ENTERPRISE, 0)
    p = getattr(company, "plan", None) or ENTERPRISE
    n = int(getattr(company, "plan_numbers", None) or 0)
    until = getattr(company, "plan_until", None)
    trial = (
        getattr(company, "trial_ends_at", None) is not None
        and p == TRIAL_PLAN
        and (until is not None)
    )
    if p == FREE:
        n = FREE_NUMBERS
    return Plan(p, n, trial=trial, until=until)


def allows(company: Any, feature: str, settings: Any = None) -> bool:
    """A company may use an Enterprise Edition feature: its plan includes it (the install's
    licence is checked where the feature loads). Billing off: yes, the licence alone decides."""
    if settings is None:
        from othor.core import plugins

        settings = plugins.settings()
    pl = of(company, settings)
    if pl.plan == ENTERPRISE:
        return True
    return feature in FEATURES[pl.plan]


def user_cap(company: Any, settings: Any) -> int | None:
    """How many people may belong to the company (None: no limit)."""
    pl = of(company, settings)
    return users(pl.plan, pl.numbers)


def token_cap(company: Any, settings: Any) -> int | None:
    """The plan's AI tokens a month (None: the install's setting). A hand-set
    `company.ai_cap_tokens` still wins, where it's read."""
    pl = of(company, settings)
    return tokens(pl.plan, pl.numbers)


def ai_cap(company: Any, settings: Any = None) -> int | None:
    """The company's own AI tokens a month for the allowance check: a hand-set
    `company.ai_cap_tokens` first, else its plan's (where plans apply), else None (the install's
    OTHOR_AI_MONTHLY_TOKENS)."""
    own = getattr(company, "ai_cap_tokens", None)
    if own is not None:
        return int(own)
    if not billing_on(settings):
        return None
    pl = of(company, settings if settings is not None else _app_settings())
    return tokens(pl.plan, pl.numbers)


def _app_settings() -> Any:
    from othor.core import plugins

    return plugins.settings()


def start_trial(company: Any, now: dt.datetime, days: int) -> None:
    """A new company that signed itself up: Scale 100 until the trial's end."""
    company.plan = TRIAL_PLAN
    company.plan_numbers = TRIAL_NUMBERS
    company.plan_until = now + dt.timedelta(days=days)


def to_free(company: Any) -> dict[str, Any]:
    """The trial ended: Free, nothing deleted. Returns before, for the event row."""
    before = snapshot(company)
    company.plan = FREE
    company.plan_numbers = FREE_NUMBERS
    company.plan_until = None
    return before


def snapshot(company: Any) -> dict[str, Any]:
    until = getattr(company, "plan_until", None)
    return {
        "plan": getattr(company, "plan", None),
        "plan_numbers": getattr(company, "plan_numbers", None),
        "plan_cycle": getattr(company, "plan_cycle", None),
        "plan_until": until.isoformat() if until else None,
    }


def suggest(watched: int, uses: Iterable[str]) -> tuple[str, int]:
    """The plan Othor AI suggests (owner, 17 Dec 2026): the first plan with every feature the
    company uses (Scale when it uses External Signals or MCP, else Growth), at the group that
    covers its numbers watched; above the largest group (10,000), Enterprise."""
    if watched > GROUPS[-1]:
        return ENTERPRISE, 0
    plan = SCALE if set(uses) & _ADDS[SCALE] else GROWTH
    return plan, group(watched)
