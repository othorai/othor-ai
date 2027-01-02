# SPDX-License-Identifier: Apache-2.0
"""The hosted plans, one table read by the app and the website (owner, 16 Dec 2026; plan
docs/plans/app-plans-billing.md, release 1).

Free · Growth · Scale · Enterprise. A paid plan is bought for a group of numbers watched (100,
400, 1,000, 3,000 or 10,000): a company pays for the smallest group that covers its count. Since
23 Dec 2026 (owner) a paid plan is priced per user a month: the group sets the price of one user
(`per_user`), and the plan's price is that times its users (`price`), with any number of users and
no minimum. Its AI tokens a month still follow the group (×1, 2, 4, 10, 20 of the plan's own at
100). A paid plan is named with its group ("Growth 400"), made here only (`name`). A feature is on
a plan, not a group: `allows(company, feature)`.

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
GROUP_TIMES = (1, 2, 4, 10, 20)  # tokens at each group, times the plan's own at 100
# a paid plan's price for one user a month, in US dollars, at each group (owner, 23 Dec 2026):
# Growth's here; Scale's is Growth's × SCALE_TIMES. No user caps and no minimum on a paid plan.
GROWTH_PER_USER_USD = tuple(Decimal(x) for x in ("5.00", "10.00", "12.50", "15.00", "25.00"))
SCALE_TIMES = Decimal("1.5")
PER_USER_USD: dict[str, tuple[Decimal, ...]] = {
    GROWTH: GROWTH_PER_USER_USD,
    SCALE: tuple((u * SCALE_TIMES).quantize(Decimal("0.01")) for u in GROWTH_PER_USER_USD),
}
BASE_TOKENS = {GROWTH: 500_000, SCALE: 1_000_000}  # AI tokens a month at 100
TOKENS_AT: dict[str, list[int]] = {p: [t * k for k in GROUP_TIMES] for p, t in BASE_TOKENS.items()}
# a paid plan's users line, on the website's cards and the app's Billing & plans
ANY_USERS = "Any number of users, with members who see only their part"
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
    GROWTH: "Everything in Free, with forecasts, Data Spy and dashboards for your teams.",
    SCALE: "Everything in Growth, with outside signals and MCP for AI.",
    ENTERPRISE: "More numbers, several companies, or on your own servers.",
}
# a paid plan's own card line, short enough for two lines (owner, 24 Dec 2026), app and website
CARD_LINES = {
    GROWTH: "See what’s ahead and why numbers move, as a team.",
    SCALE: "Watch the world outside too, and ask in your own AI.",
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


def users(plan: str, numbers: int = 0) -> int | None:
    """The users a plan allows (None: no limit). Free is for one; a paid plan is priced per user
    and takes any number (owner, 23 Dec 2026); Enterprise has no limit."""
    return FREE_USERS if plan == FREE else None


def tokens(plan: str, numbers: int) -> int | None:
    """The AI tokens a month a plan includes at its group (None: the install's own setting)."""
    if plan == FREE:
        return FREE_TOKENS
    if plan in PAID:
        return TOKENS_AT[plan][_at(numbers)]
    return None


def per_user(plan: str, numbers: int, cur: str, cycle: str = "monthly") -> Decimal:
    """What one user costs on a plan at the group that covers `numbers`: a month, or a year when
    yearly (Free and Enterprise: 0). Rupees are the dollars × 100, GST on top."""
    if plan not in PAID:
        return Decimal(0)
    u = PER_USER_USD[plan][_at(numbers)] * (INR_PER_USD if cur == "inr" else 1)
    u *= MONTHS_CHARGED_PER_YEAR if cycle == "yearly" else 1
    return u.quantize(Decimal(1) if cur == "inr" else Decimal("0.01"))


def price(plan: str, numbers: int, cur: str, cycle: str, users: int) -> Decimal:
    """A plan's price for its group and its users: one user's price × the users, a month or a
    year (Free: 0). Any number of users, no minimum (a company has at least its super admin)."""
    return per_user(plan, numbers, cur, cycle) * max(int(users), 1)


CURRENCY = {"inr": "INR", "usd": "USD"}
# a price's decimals (owner, 23 Dec 2026): dollars always to the cent ("$12.50", "$5.00"),
# rupees whole ("₹1,250")
DECIMALS = {"inr": 0, "usd": 2}


def money(amount: Decimal, cur: str, decimals: int | None = None) -> str:
    """A price in full, by the one formatter: "₹1,00,000", "$12.50" (`decimals`: the
    currency's own unless asked, as for Free's "$0")."""
    from othor.core.numbers import N, Value

    d = DECIMALS[cur] if decimals is None else decimals
    return N.show(
        Value(Decimal(amount), "money", currency=CURRENCY[cur]), scale="plain", decimals=d
    )


def _utc(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)  # SQLite gives times without a zone


def of(company: Any, settings: Any, now: dt.datetime | None = None) -> Plan:
    """The plan that applies to a company now. Billing off: Enterprise (the licence decides).
    A plan given until a day is Free after it; a trial's end is `trials.tick`'s (every minute)."""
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
    if until is not None and not trial and _utc(until) <= (now or dt.datetime.now(dt.UTC)):
        p, until = FREE, None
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


TRIAL_USERS = 1  # the 14-day free trial is for one person (owner, 23 Dec 2026)


def user_cap(company: Any, settings: Any) -> int | None:
    """How many people may belong to the company (None: no limit): one on Free and on the free
    trial; any number on a paid plan (owner, 23 Dec 2026)."""
    pl = of(company, settings)
    if pl.trial:
        return TRIAL_USERS
    return users(pl.plan, pl.numbers)


def on_trial(company: Any, settings: Any) -> bool:
    """The company is on its free trial now (plans apply)."""
    return of(company, settings).trial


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
