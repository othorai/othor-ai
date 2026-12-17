# SPDX-License-Identifier: Apache-2.0
"""Billing & plans, `/billing` (othor.plans, owner 16 Dec 2026; plan docs/plans/app-plans-billing.md
release 1): the company's plan, the four plans to choose from, and what it uses. Every figure
is made by othor.plans and printed by the one formatter; no payment yet (release 3), so a paid
plan is bought by talking to us."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from othor import plans
from othor.core.numbers import N

CYCLES = ("yearly", "monthly")
CURS = ("inr", "usd")
PICKS = (plans.FREE, plans.GROWTH, plans.SCALE, plans.ENTERPRISE)


def _count(n: int) -> str:
    return N.show(N.count(n))


def _short(n: int) -> str:
    return N.show(N.count(n), short=True)


def users_line(n: int, first_paid: bool) -> str:
    if n == 1:
        return "1 user"
    return f"Up to {_count(n)} users" + (
        ", with members who see only their part" if first_paid else ""
    )


def tokens_line(n: int) -> str:
    return f"{_short(n)} AI tokens a month"


@dataclass
class Card:
    plan: str
    name: str
    tag: str  # "Your plan", "Your trial plan", "After your trial", ""
    tone: str  # "accent" · "amber" · "grey" · ""
    price: str  # "₹1,00,000", "₹0", "Talk to us"
    per: str  # "a year · up to 400 numbers"
    line: str
    points: list[str]
    on: bool  # the one picked
    href: str  # pick it, in place


@dataclass
class Choice:
    size: int
    cycle: str
    cur: str
    pick: str
    sizes: list[tuple[str, str, bool]]  # label, href, on
    cycles: list[tuple[str, str, bool]]
    curs: list[tuple[str, str, bool]]
    cards: list[Card]
    bar_title: str  # "Growth 400 · ₹1,00,000 a year"
    bar_sub: str
    action: str  # the bar's button: "Talk to us to buy", "Stay on Free after the trial", …
    action_href: str
    note: str


@dataclass
class Billing:
    plan: plans.Plan
    title: str  # "Scale 100"
    tag: str  # "Free trial · 9 days left", "Given until 31 Jan 2027", "Your plan"
    tone: str
    sub: str
    after: tuple[str, str] | None  # a trial's "After 30 Dec" row: (title, sub)
    can_buy: bool
    owner_line: str  # an admin's "Only <name>, the super admin, can change the plan"
    choice: Choice
    folded: bool  # a paid plan: Choose a plan opens from "Change plan" (owner, 16 Dec 2026)
    action: str  # the Your plan row's button: "See plans" or "Change plan"
    use: list[dict[str, Any]] = field(default_factory=list)


def _cur_of(company: Any) -> str:
    return "inr" if (getattr(company, "currency", None) or "INR") == "INR" else "usd"


def _on(company: Any, t: dt.datetime) -> str:
    from othor.core import fmt
    from othor.core.localtime import local_date

    # the last day it covers: a plan to midnight shows the day before
    return fmt.day_month_year(local_date(company, t - dt.timedelta(seconds=1)))


def _day_month(company: Any, t: dt.datetime) -> str:
    from othor.core import fmt
    from othor.core.localtime import local_date

    return fmt.day_month(local_date(company, t))


def _days_left(until: dt.datetime, now: dt.datetime) -> int:
    u = until if until.tzinfo else until.replace(tzinfo=dt.UTC)
    return max(0, -(-int((u - now).total_seconds()) // 86400))


def _what(plan: str, numbers: int) -> str:
    users = plans.users(plan, numbers)
    tokens = plans.tokens(plan, numbers)
    bits = []
    if users is not None:
        bits.append("1 user" if users == 1 else f"{_count(users)} users")
    if tokens is not None:
        bits.append(tokens_line(tokens))
    return ", ".join(bits)


def _card(
    p: str, size: int, cycle: str, cur: str, current: plans.Plan, pick: str, url: Any
) -> Card:
    per_word = "a year" if cycle == "yearly" else "a month"
    if p == plans.FREE:
        price, per = (
            plans.money(plans.price(p, 0, cur, cycle), cur),
            (f"Your top {_count(plans.FREE_NUMBERS)} numbers"),
        )
        points = [
            "1 user",
            "A suggested plan when you need more",
            "Morning Brief, Action plan and Sweep",
            "Business Model, Ask Othor AI and Big Picture",
            tokens_line(plans.FREE_TOKENS),
            "Help centre",
        ]
    elif p == plans.ENTERPRISE:
        price, per = "Talk to us", "Priced for your company"
        points = [
            "Everything in Scale",
            f"More than {_count(plans.USERS_AT[plans.SCALE][-1])} users",
            "Several companies on one account",
            "On othor.ai or on your own servers",
        ]
    else:
        price = plans.money(plans.price(p, size, cur, cycle), cur)
        per = f"{per_word} · up to {_count(size)} numbers"
        before = plans.PLAN_WORDS[plans.FREE if p == plans.GROWTH else plans.GROWTH]
        points = [
            f"Everything in {before}",
            users_line(plans.users(p, size) or 0, p == plans.GROWTH),
            *plans.ADDS[p],
            tokens_line(plans.tokens(p, size) or 0),
            plans.SUPPORT[p],
        ]
    tag, tone = "", ""
    if current.plan == p and not current.trial and p != plans.ENTERPRISE:
        tag, tone = "Your plan", "accent"
    elif current.trial and p == current.plan:
        tag, tone = "Your trial plan", "amber"
    elif current.trial and p == plans.FREE:
        tag, tone = "After your trial", "grey"
    name = plans.name(p, size) if p in plans.PAID else plans.PLAN_WORDS[p]
    return Card(p, name, tag, tone, price, per, plans.LINES[p], points, p == pick, url(pick=p))


def choice(company: Any, current: plans.Plan, size: int, cycle: str, cur: str, pick: str) -> Choice:
    def url(**kw: Any) -> str:
        q = {"size": size, "cycle": cycle, "cur": cur, "pick": pick, **kw}
        return "/billing?" + "&".join(f"{k}={v}" for k, v in q.items()) + "#choose"

    sizes = [(_count(g), url(size=g), g == size) for g in plans.GROUPS[:-1]]
    free_months = 12 - plans.MONTHS_CHARGED_PER_YEAR
    words = {"yearly": f"Yearly · {free_months} months free", "monthly": "Monthly"}
    cycles = [(words[c], url(cycle=c), c == cycle) for c in CYCLES]
    curs = [("₹ INR" if c == "inr" else "$ USD", url(cur=c), c == cur) for c in CURS]
    cards = [_card(p, size, cycle, cur, current, pick, url) for p in PICKS]
    per_word = "a year" if cycle == "yearly" else "a month"
    tax = "GST is added to the invoice" if cur == "inr" else "Taxes are added to the invoice"
    if pick in plans.PAID:
        price = plans.money(plans.price(pick, size, cur, cycle), cur)
        title = f"{plans.name(pick, size)} · {price} {per_word}"
        same = current.plan == pick and current.numbers == size and not current.trial
        action = "" if same else "Talk to us to buy"
        sub = tax if not same else "Your plan"
        href = "?panel=contact&topic=sales"
    elif pick == plans.FREE:
        title = "Free · " + plans.money(plans.price(pick, 0, cur, cycle), cur)
        sub = f"Your top {_count(plans.FREE_NUMBERS)} numbers, 1 user · nothing is deleted"
        action = "Stay on Free after the trial" if current.trial else ""
        href = "/billing#plan"
    else:
        title, sub, action, href = (
            "Enterprise",
            "Priced for your company",
            "Talk to us",
            ("?panel=contact&topic=sales"),
        )
    note = (
        "These set the price of Growth and Scale. You pay for the size, not each number. "
        "You can't change the currency after you buy."
    )
    return Choice(
        size, cycle, cur, pick, sizes, cycles, curs, cards, title, sub, action, href, note
    )


def view(
    company: Any,
    settings: Any,
    viewer: Any,
    owner_name: str | None,
    people: int,
    tokens_used: int,
    now: dt.datetime,
    size: int | None = None,
    cycle: str | None = None,
    cur: str | None = None,
    pick: str | None = None,
    opened: bool = False,
) -> Billing:
    pl = plans.of(company, settings)
    cur = cur if cur in CURS else _cur_of(company)
    cycle = cycle if cycle in CYCLES else "yearly"  # owner decision 2: yearly first
    size = plans.group(size) if size else (pl.numbers if pl.plan in plans.PAID else plans.GROUPS[0])
    if pick not in PICKS:
        pick = pl.plan if pl.plan in plans.PAID and not pl.trial else plans.GROWTH
    what = _what(pl.plan, pl.numbers)
    after = None
    if pl.trial and pl.until is not None:
        left = _days_left(pl.until, now)
        tag, tone = f"Free trial · {_count(left)} day{'' if left == 1 else 's'} left", "amber"
        sub = f"Every feature, {what}, until {_on(company, pl.until)}"
        after = (
            f"After {_day_month(company, pl.until)}",
            f"Free: your top {_count(plans.FREE_NUMBERS)} numbers, 1 user · nothing is deleted",
        )
    elif pl.plan == plans.FREE:
        tag, tone = "Your plan", "accent"
        sub = f"Your top {_count(plans.FREE_NUMBERS)} numbers, {what}"
    elif pl.until is not None:
        tag, tone = f"Given until {_on(company, pl.until)}", "accent"
        sub = f"Every {plans.PLAN_WORDS[pl.plan]} feature, {what}"
    elif pl.plan in plans.PAID:
        tag, tone = (company.plan_cycle or "monthly").capitalize(), "accent"
        sub = what
    else:
        tag, tone, sub = "Your plan", "accent", "Every feature, as agreed with Othor AI"
    can_buy = bool(getattr(viewer, "is_super_admin", False))
    owner_line = (
        ""
        if can_buy
        else f"Only {owner_name}, the super admin, can change the plan"
        if owner_name
        else "Only the super admin can change the plan"
    )
    use: list[dict[str, Any]] = []
    cap = plans.users(pl.plan, pl.numbers)
    use.append(
        {
            "title": "Users",
            "sub": "Super admin, admins and members",
            "value": f"{_count(people)} of {_count(cap)}" if cap else _count(people),
            "share": min(people / cap, 1.0) if cap else None,
        }
    )
    tcap = plans.ai_cap(company, settings) or getattr(settings, "ai_monthly_tokens", 0) or None
    use.append(
        {
            "title": "AI this month",
            "sub": "Chat, Big Picture and brief sentences",
            "href": "/usage",
            "value": f"{_short(tokens_used)} of {_short(tcap)} tokens"
            if tcap
            else _short(tokens_used),
            "share": min(tokens_used / tcap, 1.0) if tcap else None,
        }
    )
    folded = pl.plan in plans.PAID and not pl.trial and pl.until is None and not opened
    paid = pl.plan in plans.PAID and not pl.trial and pl.until is None
    action = "Change plan" if paid and can_buy else "See plans"
    return Billing(
        pl, pl.name, tag, tone, sub, after, can_buy, owner_line,
        choice(company, pl, size, cycle, cur, pick), folded, action, use,
    )  # fmt: skip


def seats(company: Any, settings: Any, people: int) -> dict[str, Any] | None:
    """People's line where plans apply: "4 of 10 users on Growth 400"; at the cap, what allows
    more ("Growth 1,000 or Scale 400")."""
    if not plans.billing_on(settings):
        return None
    pl = plans.of(company, settings)
    cap = plans.users(pl.plan, pl.numbers)
    if cap is None:
        return None
    full = people >= cap
    more = ""
    if full:
        options = []
        if pl.plan in plans.PAID and pl.numbers < plans.GROUPS[-1]:
            nxt = plans.GROUPS[plans.GROUPS.index(plans.group(pl.numbers)) + 1]
            options.append(plans.name(pl.plan, nxt))
        if pl.plan in (plans.FREE, plans.GROWTH):
            options.append(plans.name(plans.SCALE if pl.plan == plans.GROWTH else plans.GROWTH,
                                      max(pl.numbers, plans.GROUPS[0])))  # fmt: skip
        more = " or ".join(options)
    return {
        "text": f"{_count(people)} of {_count(cap)} users on {pl.name}",
        "full": full,
        "more": f"Invite more on {more}" if more else "",
    }
