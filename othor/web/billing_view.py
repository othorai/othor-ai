# SPDX-License-Identifier: Apache-2.0
"""Billing & plans, `/billing` (othor.plans, owner 16 Dec 2026; plan docs/plans/app-plans-billing.md
release 1): the company's plan, the four plans to choose from, and what it uses. Every figure
is made by othor.plans and printed by the one formatter. With `OTHOR_BILLING=plans` a paid plan
is bought by talking to us; with `stripe` (0.60) the bar's button goes to Stripe Checkout, and a
paid plan shows its card, its invoices and a payment that didn't go through."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from othor import plans
from othor.core.numbers import N

CYCLES = ("yearly", "monthly")
CURS = ("inr", "usd")
PICKS = (plans.FREE, plans.GROWTH, plans.SCALE, plans.ENTERPRISE)
# the size picker's last stop, "More than 10,000" (owner, 17 Dec 2026, as the site's slider): it
# alone shows the Enterprise card; every other stop shows Free, Growth and Scale
MORE = plans.GROUPS[-1] + 1


def _count(n: int) -> str:
    return N.show(N.count(n))


def _short(n: int) -> str:
    return N.show(N.count(n), short=True)


def users_line(n: int | None) -> str:
    """A plan's users: "1 user" on Free; a paid plan takes any number (owner, 23 Dec 2026)."""
    if n == 1:
        return "1 user"
    if n is None:
        return plans.ANY_USERS
    return f"Up to {_count(n)} users"


def users_count(n: int) -> str:
    """ "1 user", "3 users"."""
    return f"{_count(n)} user{'' if n == 1 else 's'}"


def tokens_line(n: int) -> str:
    return f"{_short(n)} AI tokens a month"


@dataclass
class Card:
    plan: str
    name: str
    tag: str  # "Your plan", "Your trial plan", "After your trial", ""
    tone: str  # "accent" · "amber" · "grey" · ""
    price: str  # "₹1,000", "₹0", "Talk to us" (a paid plan's: one user's)
    per: str  # "a user a year · up to 400 numbers"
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
    bar_title: str  # "Growth 400 · ₹30,000 a year" (one user's price × the company's users)
    bar_sub: str
    action: str  # the bar's button: "Upgrade to Growth 400", "Stay on Free after the trial", …
    action_href: str
    note: str
    # 0.60, Stripe: the bar's button posts here ("/billing/checkout" or "/billing/portal") with
    # these fields, instead of following action_href
    post: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    # a change to a paid plan: what it adds and when, or when it starts (owner, 24 Dec 2026)
    due: str = ""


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
    folded: (
        bool  # Choose a plan opens only from "See all plans" / "Change plan" (owner, 17 Dec 2026)
    )
    action: str  # the Your plan row's button: "See all plans" or "Change plan"
    use: list[dict[str, Any]] = field(default_factory=list)
    suggestion: dict[str, Any] | None = None  # Othor AI's suggested plan (owner, 17 Dec 2026)
    # 0.60, Stripe: the card row (title, sub), the paid invoices, the failed-payment line
    payment: dict[str, str] | None = None
    invoices: list[dict[str, str]] = field(default_factory=list)
    failed: str = ""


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


def _what(plan: str, numbers: int, trial: bool = False) -> str:
    users = plans.TRIAL_USERS if trial else plans.users(plan, numbers)
    tokens = plans.tokens(plan, numbers)
    bits = []
    if users is not None:
        bits.append(users_count(users))
    elif plan in plans.PAID:
        bits.append("any number of users")
    if tokens is not None:
        bits.append(tokens_line(tokens))
    return ", ".join(bits)


def _card(
    p: str, size: int, cycle: str, cur: str, current: plans.Plan, pick: str, url: Any
) -> Card:
    per_word = "a year" if cycle == "yearly" else "a month"
    if p == plans.FREE:
        price, per = (
            plans.money(plans.per_user(p, 0, cur, cycle), cur, 0),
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
            f"More than {_count(plans.GROUPS[-1])} numbers",
            "Several companies on one account",
            "On othor.ai or on your own servers",
        ]
    else:
        price = plans.money(plans.per_user(p, size, cur, cycle), cur)
        per = f"a user {per_word} · up to {_count(size)} numbers"
        before = plans.PLAN_WORDS[plans.FREE if p == plans.GROWTH else plans.GROWTH]
        points = [
            f"Everything in {before}",
            users_line(plans.users(p, size)),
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
    line = plans.CARD_LINES.get(p, plans.LINES[p])
    return Card(p, name, tag, tone, price, per, line, points, p == pick, url(pick=p))


def choice(
    company: Any,
    current: plans.Plan,
    size: int,
    cycle: str,
    cur: str,
    pick: str,
    more: bool = False,
    stripe: bool = False,
    people: int = 1,
) -> Choice:
    def url(**kw: Any) -> str:
        q = {"size": MORE if more else size, "cycle": cycle, "cur": cur, "pick": pick, **kw}
        return "/billing?" + "&".join(f"{k}={v}" for k, v in q.items()) + "#choose"

    sizes = [
        (_count(g), url(size=g, pick=_paid(pick)), g == size and not more) for g in plans.GROUPS
    ]
    sizes.append(
        (f"More than {_count(plans.GROUPS[-1])}", url(size=MORE, pick=plans.ENTERPRISE), more)
    )
    free_months = 12 - plans.MONTHS_CHARGED_PER_YEAR
    words = {"yearly": f"Yearly · {free_months} months free", "monthly": "Monthly"}
    # on Stripe the switch is on Stripe's payment page (owner, 24 Dec 2026): none here
    cycles = [] if stripe else [(words[c], url(cycle=c), c == cycle) for c in CYCLES]
    curs = [("₹ INR" if c == "inr" else "$ USD", url(cur=c), c == cur) for c in CURS]
    shown = (plans.ENTERPRISE,) if more else (plans.FREE, plans.GROWTH, plans.SCALE)
    cards = [_card(p, size, cycle, cur, current, pick, url) for p in shown]
    per_word = "a year" if cycle == "yearly" else "a month"
    tax = "GST is added to the invoice" if cur == "inr" else "Taxes are added to the invoice"
    if pick in plans.PAID:
        # a paid plan is priced per user (owner, 23 Dec 2026): the bar's price is for the
        # company's users now, and says so
        price = plans.money(plans.price(pick, size, cur, cycle, people), cur)
        title = f"{plans.name(pick, size)} · {price} {per_word}"
        same = current.plan == pick and current.numbers == size and not current.trial
        # owner, 17 Dec 2026: the bar names the plan ("Upgrade to Growth 400");
        # a move to a smaller paid plan says "Change to"
        smaller = (
            current.plan in plans.PAID
            and not current.trial
            and plans.per_user(pick, size, cur, cycle)
            < plans.per_user(current.plan, current.numbers, cur, cycle)
        )
        action = (
            "" if same else ("Change to " if smaller else "Upgrade to ") + plans.name(pick, size)
        )
        each = plans.money(plans.per_user(pick, size, cur, cycle), cur)
        users_at = f"{users_count(people)} at {each} a user"
        sub = f"{users_at} · {tax}" if not same else f"Your plan · {users_at}"
        href = "?panel=contact&topic=sales"
    elif pick == plans.FREE:
        title = "Free · " + plans.money(plans.per_user(pick, 0, cur, cycle), cur, 0)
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
        "The size sets the price of each user on Growth and Scale, with any number of users. "
        "You pay for the size, not each number. You can't change the currency after you buy."
    )
    if stripe and cycle == "monthly":
        note += f" Pay yearly and get {free_months} months free: switch on the payment page."
    post, fields = "", {}
    if stripe and pick in plans.PAID and action:
        # a paid plan's change is confirmed on Stripe's own page (the Customer Portal)
        post = "/billing/portal" if on_stripe(company) else "/billing/checkout"
        fields = {"plan": pick, "size": str(size), "cycle": cycle, "cur": cur}
    return Choice(
        size, cycle, cur, pick, sizes, cycles, curs, cards, title, sub, action, href, note,
        post, fields,
    )  # fmt: skip


def cycle_of(company: Any) -> str:
    c = getattr(company, "plan_cycle", None)
    return c if c in CYCLES else "monthly"


def at_renewal(company: Any, plan: str, size: int, cycle: str) -> bool:
    """Whether a change to a paid plan waits for the renewal: a lower price (the portal's
    `schedule_at_period_end`)."""
    cur = company.plan_currency
    return plans.per_user(plan, size, cur, cycle) < plans.per_user(
        company.plan, company.plan_numbers or 0, cur, cycle
    )


def due_line(company: Any, ch: Choice, cost: int | None) -> str:
    """What the picked change adds, in plain words: "About ₹3,750 + GST more on your next bill, for
    the rest of this month". `cost`: `seats.change_cost`, in paise or cents."""
    if ch.post != "/billing/portal":
        return ""
    if at_renewal(company, ch.pick, ch.size, ch.cycle):
        t = getattr(company, "billing_renews_at", None)
        return f"Starts when your plan renews{f' on {_on(company, t)}' if t else ''}"
    if cost is None or cost <= 0:
        return ""
    from decimal import ROUND_HALF_UP, Decimal

    whole = Decimal(cost).scaleb(-2).quantize(Decimal(1), ROUND_HALF_UP)
    tax = "GST" if ch.cur == "inr" else "taxes"
    amount = f"About {plans.money(whole, ch.cur)} + {tax}"
    if ch.cycle == "yearly":
        return f"{amount} now, for the rest of this year"
    return f"{amount} more on your next bill, for the rest of this month"


def on_stripe(company: Any) -> bool:
    """The company pays through Stripe now: a subscription on a paid plan."""
    return bool(getattr(company, "billing_subscription_id", None)) and (
        getattr(company, "plan", None) in plans.PAID
    )


def _minor(n: int) -> Any:
    """An amount in paise or cents, as a Decimal of the currency's unit."""
    from decimal import Decimal

    d = Decimal(int(n)).scaleb(-2)
    return d.quantize(Decimal(1)) if d == d.to_integral_value() else d


def invoice_rows(company: Any, rows: list[Any]) -> list[dict[str, str]]:
    """Billing & plans' Invoices: what for, the day, the amount, the tax, the total, Stripe's
    PDF. Every figure by the one formatter."""
    from othor.core import fmt
    from othor.core.localtime import local_date

    out = []
    for r in rows:
        cur = r.currency if r.currency in plans.CURRENCY else "inr"
        what = plans.name(r.plan, r.plan_numbers or 0) if r.plan in plans.PLANS else "Othor AI"
        tax_word = "GST" if cur == "inr" else "Tax"
        out.append(
            {
                "title": what + (f" · {r.plan_cycle}" if r.plan_cycle else ""),
                "sub": f"{fmt.day_month_year(local_date(company, r.issued_at))} · "
                f"{plans.money(_minor(r.amount), cur)} + {tax_word} "
                f"{plans.money(_minor(r.tax), cur)}",
                "total": plans.money(_minor(r.total), cur),
                "pdf": r.pdf_url or "",
            }
        )
    return out


def _paid(pick: str) -> str:
    """A size stop keeps a paid pick; from Enterprise or Free it picks Growth."""
    return pick if pick in plans.PAID else plans.GROWTH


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
    watched: int | None = None,
    uses: tuple[str, ...] = (),
    invoices: list[Any] | None = None,
    added: int = 0,
    cost: Callable[[Choice], int | None] | None = None,
) -> Billing:
    from othor import billing

    stripe = billing.on(settings)
    pl = plans.of(company, settings, now)
    paid_cur = getattr(company, "plan_currency", None)
    # the currency can't change once bought (Checkout would refuse a second one)
    cur = paid_cur if paid_cur in CURS and stripe else cur if cur in CURS else _cur_of(company)
    if stripe:  # monthly or yearly is picked on Stripe's page (owner, 24 Dec 2026), not here
        cycle = cycle_of(company) if on_stripe(company) else "monthly"
    elif cycle not in CYCLES:
        cycle = "yearly"  # yearly first (owner decision 2)
    more = bool(size and size > plans.GROUPS[-1])
    size = plans.group(size) if size else (pl.numbers if pl.plan in plans.PAID else plans.GROUPS[0])
    if pick not in PICKS:
        pick = pl.plan if pl.plan in plans.PAID and not pl.trial else plans.GROWTH
    if more:
        pick = plans.ENTERPRISE
    elif pick == plans.ENTERPRISE:
        pick = plans.GROWTH
    what = _what(pl.plan, pl.numbers, pl.trial)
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
        sub = what[:1].upper() + what[1:]  # "Any number of users, 1M AI tokens a month"
        renews = getattr(company, "billing_renews_at", None)
        if stripe and on_stripe(company):
            pcur = paid_cur if paid_cur in CURS else _cur_of(company)
            pcycle = company.plan_cycle if company.plan_cycle in CYCLES else "monthly"
            # the users paid for × one user's price (owner, 23 Dec 2026): "12 users × ₹1,250 =
            # ₹15,000 a month"; Stripe's count once it has told us, else the people now
            paid_for = getattr(company, "billing_seats", None) or people
            each = plans.money(plans.per_user(pl.plan, pl.numbers, pcur, pcycle), pcur)
            price = plans.money(plans.price(pl.plan, pl.numbers, pcur, pcycle, paid_for), pcur)
            per = "a year" if pcycle == "yearly" else "a month"
            tax = "GST" if pcur == "inr" else "taxes"
            sub += (f" · renews {_on(company, renews)}" if renews else "") + (
                f" · {users_count(paid_for)} × {each} = {price} {per} + {tax}"
            )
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
    size_cap = (
        plans.FREE_NUMBERS
        if pl.plan == plans.FREE
        else pl.numbers
        if pl.plan in plans.PAID
        else None
    )
    if watched is None:
        nvalue, nshare = "Counted after the first night", None
    else:
        nvalue = f"{_count(watched)} of {_count(size_cap)}" if size_cap else _count(watched)
        nshare = min(watched / size_cap, 1.0) if size_cap else None
    use.append(
        {
            "title": "Numbers watched",
            "sub": "Each number for each of its parts, as last night's run computed them",
            "value": nvalue,
            "share": nshare,
            "over": bool(size_cap and watched is not None and watched > size_cap),
        }
    )
    cap = plans.TRIAL_USERS if pl.trial else plans.users(pl.plan, pl.numbers)
    users_sub = "Super admin, admins and members"
    if added > 0:  # Stripe's next invoice: users added since the last one (owner, 23 Dec 2026)
        users_sub += f" · +{_count(added)} user{'' if added == 1 else 's'} since your last invoice"
    use.append(
        {
            "title": "Users",
            "sub": users_sub,
            # People is the only place users are managed (owner, 23 Dec 2026)
            "href": "/people" if pl.plan in plans.PAID and not pl.trial else "",
            "link": "Manage people",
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
            "link": "AI usage",
            "value": f"{_short(tokens_used)} of {_short(tcap)} tokens"
            if tcap
            else _short(tokens_used),
            "share": min(tokens_used / tcap, 1.0) if tcap else None,
        }
    )
    ch = choice(company, pl, size, cycle, cur, pick, more, stripe, people)
    ch.due = due_line(company, ch, cost(ch) if cost is not None and can_buy else None)
    folded = not opened  # owner, 17 Dec 2026: folded on every plan until "See all plans" is clicked
    paid = pl.plan in plans.PAID and not pl.trial and pl.until is None
    action = "Change plan" if paid and can_buy else "See all plans"
    return Billing(
        pl, pl.name, tag, tone, sub, after, can_buy, owner_line,
        ch, folded, action, use,
        _suggestion(pl, watched, uses, cur, people, cycle if stripe else "yearly"),
        _payment(company) if stripe else None,
        invoice_rows(company, invoices or []) if stripe else [],
        failed_line(company, settings),
    )  # fmt: skip


CARD_WORDS = {
    "amex": "American Express",
    "mastercard": "Mastercard",
    "visa": "Visa",
    "rupay": "RuPay",
    "diners": "Diners Club",
    "discover": "Discover",
    "jcb": "JCB",
}


def _payment(company: Any) -> dict[str, str] | None:
    """The card row on a paid Stripe plan: "Visa ending 4242", changed on Stripe."""
    if not on_stripe(company):
        return None
    brand = (getattr(company, "billing_card_brand", None) or "").strip()
    last4 = getattr(company, "billing_card_last4", None)
    words = CARD_WORDS
    if last4:
        title = f"{words.get(brand.lower(), brand.capitalize() or 'Card')} ending {last4}"
    else:
        title = "Your card on Stripe"
    yearly = " · switch to yearly there too" if cycle_of(company) == "monthly" else ""
    return {"title": title, "sub": f"Kept by Stripe, with your invoices{yearly}"}


def failed_line(company: Any, settings: Any) -> str:
    """A payment that didn't go through (0.60): the line on Home and Billing & plans."""
    from othor import billing
    from othor.billing.events import pay_by

    if not billing.on(settings) or getattr(company, "billing_failed_at", None) is None:
        return ""
    if getattr(company, "plan", None) not in plans.PAID:
        return ""
    name = plans.name(company.plan, company.plan_numbers or 0)
    return f"Update your card by {pay_by(company)} to stay on {name}."


_FEATURE_WORDS = {"outside_signals": "External Signals", "mcp": "MCP for AI"}


def _suggestion(
    pl: plans.Plan,
    watched: int | None,
    uses: tuple[str, ...],
    cur: str,
    people: int = 1,
    cycle: str = "yearly",
) -> dict[str, Any] | None:
    """Othor AI's suggested plan, from the numbers watched and the features used (owner, 17 Dec
    2026): shown on a trial, on Free, on given months, and on a paid plan its numbers outgrew;
    never on Enterprise or a paid plan that still fits. The figures are code's (plans.price)."""
    if watched is None or pl.plan == plans.ENTERPRISE:
        return None
    paid = pl.plan in plans.PAID and not pl.trial and pl.until is None
    if paid and watched <= pl.numbers:
        return None
    plan, size = plans.suggest(watched, uses)
    if plan == plans.ENTERPRISE:
        return {
            "title": "Suggested: Enterprise",
            "sub": f"Your {_count(watched)} numbers are more than {_count(plans.GROUPS[-1])}",
            "button": "Talk to us",
            "href": "?panel=contact&topic=sales",
            "panel": True,
        }
    used = [w for k, w in _FEATURE_WORDS.items() if k in uses]
    why = [f"your {_count(watched)} numbers fit in {_count(size)}"]
    if used:
        why.append(f"you use {' and '.join(used)}")
    price = plans.money(plans.price(plan, size, cur, cycle, people), cur)
    per = "a year" if cycle == "yearly" else "a month"
    name = plans.name(plan, size)
    return {
        "title": f"Suggested: {name}",
        "sub": f"{'; '.join(why).capitalize()} · {price} {per} for {users_count(people)}",
        "button": f"Keep {name}" if (pl.plan, pl.numbers) == (plan, size) else f"Upgrade to {name}",
        "href": f"/billing?size={size}&cycle={cycle}&cur={cur}&pick={plan}#choose",
        "panel": False,
    }


def seats(company: Any, settings: Any, people: int) -> dict[str, Any] | None:
    """People's line where plans apply and the plan has a cap (Free: "1 of 1 users on Free"); at
    the cap, what allows more ("Growth 100"). A paid plan takes any number of users (owner,
    23 Dec 2026), so it shows none."""
    if not plans.billing_on(settings):
        return None
    pl = plans.of(company, settings)
    cap = plans.user_cap(company, settings)
    if cap is None:
        return None
    full = people >= cap
    if pl.trial:  # the free trial is for one person (owner, 23 Dec 2026)
        return {
            "text": f"{_count(people)} of {_count(cap)} users on the free trial",
            "full": full,
            "more": "Buy a plan to add your team" if full else "",
        }
    more = plans.name(plans.GROWTH, plans.GROUPS[0]) if full else ""
    return {
        "text": f"{_count(people)} of {_count(cap)} users on {pl.name}",
        "full": full,
        "more": f"Invite more on {more}" if more else "",
    }
