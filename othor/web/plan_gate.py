# SPDX-License-Identifier: Apache-2.0
"""A feature the company's plan doesn't include, shown in place (othor.plans, 16 Dec 2026; plan
docs/plans/app-plans-billing.md A.4).

`gate(feature)` is the dependency every Enterprise Edition route carries (othor_ee adds it in
one place). Where billing is off it does nothing. On a plan without the feature, a page asks
for it in place ("On Growth · See all plans"), never a dead page; a partial or an action answers
403; a member sees nothing (404): members never see a lock or a price.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, Response

from othor import plans

# what each feature does, in plain words, for its lock (title, line)
LOCKS: dict[str, tuple[str, str]] = {
    "forecasts": (
        "Forecasts",
        "Each night Othor AI forecasts your numbers for the weeks ahead and says which goals "
        "they reach at today's pace.",
    ),
    "data_spy": (
        "Data Spy",
        "Othor AI looks into what moved a number, part by part, and asks the people who "
        "would know.",
    ),
    "look_back": (
        "Look back",
        "Othor AI checks what happened after a change you made, against what would have "
        "happened without it.",
    ),
    "discover": (
        "Dashboards",
        "Dashboards Othor AI finds for you, and your own, kept up to date every night and "
        "shared with your team.",
    ),
    "plain_facts": (
        "Weekly Digest",
        "Every Monday, the week in one page: what moved, what held and what to watch.",
    ),
    "members": (
        "People",
        "Invite admins who apply changes, and members who see only their part of the business.",
    ),
    "outside_signals": (
        "External Signals",
        "Prices, weather and the economy beside your own numbers, tested each night for a link.",
    ),
    "mcp": (
        "MCP for AI",
        "Your numbers, with their definitions, in the AI tools your team already uses.",
    ),
}


def _settings(request: Request) -> Any:
    from othor.web.context import services

    return services(request).settings


def page_allows(ctx: Any, feature: str) -> bool:
    """In a template's context: the page's company may use the feature."""
    request, company = ctx.get("request"), ctx.get("company")
    if request is None or company is None:
        return True
    return plans.allows(company, feature, _settings(request))


def gate(feature: str) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        from othor.web.context import resolve_site
        from othor.web.routes.pages import Bounce, signed_in

        settings = _settings(request)
        if not plans.billing_on(settings):
            return
        company = resolve_site(request).company
        if company is None or plans.allows(company, feature, settings):
            return
        o = signed_in(request)  # not signed in: to /login, as the page itself would
        if o.viewer.is_member:
            from othor.web.routes.auth import not_found

            raise Bounce(not_found(request, o.site))
        if request.method != "GET" or request.headers.get("HX-Request"):
            raise Bounce(Response("Not on your plan.", status_code=403))
        raise Bounce(locked_page(request, o, feature))

    return check


def lock_words(feature: str, company: Any, settings: Any) -> dict[str, Any]:
    """The lock's words: the feature, its plan ("On Growth"), and its lowest price, a user."""
    title, line = LOCKS.get(feature, (feature.replace("_", " ").capitalize(), ""))
    plan = plans.first_plan(feature)
    cur = "inr" if (getattr(company, "currency", None) or "INR") == "INR" else "usd"
    first = plans.GROUPS[0]
    from_ = (
        f"From {plans.money(plans.per_user(plan, first, cur, 'monthly'), cur)} a user a month, "
        f"on {plans.name(plan, first)}"
        if plan in plans.PAID
        else ""
    )
    plural = title in ("Forecasts", "Dashboards", "External Signals")
    return {
        "title": title,
        "head": f"{title} {'are' if plural else 'is'} on {plans.PLAN_WORDS[plan]}",
        "line": line,
        "plan_word": plans.PLAN_WORDS[plan],
        "from_line": from_,
    }


def locked_page(request: Request, o: Any, feature: str) -> HTMLResponse:
    from othor.web.routes.auth import page
    from othor.web.routes.pages import shell_ctx

    w = lock_words(feature, o.company, _settings(request))
    nav = {
        "data_spy": "data-spy",
        "discover": "dashboards",
        "plain_facts": "weekly_digest",
        "members": "people",
        "outside_signals": "outside",
    }.get(feature, feature)
    return page(request, "pages/plan_locked.html", {**shell_ctx(o, nav), "lock": w})
