# SPDX-License-Identifier: Apache-2.0
"""Billing & plans, `/billing` (owner, 16 Dec 2026): its own page below Settings, where plans
apply (OTHOR_BILLING). The super admin sees and chooses; admins see it read-only; members and
installs without plans get a 404. The pickers redraw the page's part in place.

0.60, with `OTHOR_BILLING=stripe` only (`stripe_router`, not even registered otherwise): the plan
bar's button starts Stripe Checkout (`POST /billing/checkout`, the super admin only), a paid plan
changes on Stripe's Customer Portal (`POST /billing/portal`), `/billing/done` waits for Stripe in
place, and Stripe's webhook is `POST /billing/stripe` (any host, no sign-in, no CSRF: its
signature is the check)."""

from __future__ import annotations

import logging
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from othor import plans
from othor.core.models import AppUser, Membership
from othor.core.tenancy import tenant_scope
from othor.web import billing_view
from othor.web.context import services
from othor.web.routes.auth import not_found, page
from othor.web.routes.pages import Owner, shell_ctx, signed_in
from othor.web.security import check_csrf

log = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)


@router.get("/billing", response_class=HTMLResponse)
def billing(
    request: Request,
    size: int | None = None,
    cycle: str | None = None,
    cur: str | None = None,
    pick: str | None = None,
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    if not plans.billing_on(svc.settings) or o.viewer.is_member:
        return not_found(request, o.site)
    from othor.ai import usage

    now = svc.clock()
    with svc.sf() as s, tenant_scope(o.company.id):
        people = int(s.scalar(sa.select(sa.func.count()).select_from(Membership)) or 0)
        owner = s.scalars(
            sa.select(AppUser.name)
            .join(Membership, Membership.user_id == AppUser.id)
            .where(Membership.role == "owner")
        ).first()
        used = usage.used_this_month(s, ZoneInfo(o.company.timezone), now)
        watched = _watched(s, svc.settings)
        uses = _uses(s)
        invoices = _invoices(s, svc.settings)
    added = _added(svc.settings, o.company)
    b = billing_view.view(
        o.company, svc.settings, o.viewer, owner, people, used, now,
        size=size, cycle=cycle, cur=cur, pick=pick,
        opened=any(v is not None for v in (size, cycle, cur, pick)), watched=watched, uses=uses,
        invoices=invoices, added=added, cost=lambda ch: _cost(svc.settings, o.company, ch, now),
    )  # fmt: skip
    return page(request, "pages/billing.html", {**shell_ctx(o, "billing"), "b": b})


def _watched(s: Any, settings: Any) -> int | None:
    """Numbers watched, from the last night's sealed series (`figures.numbers_watched`); None
    before the first night. Read from the run's page index and kept per run (0.61, speed)."""
    from othor.billing import seats

    return seats.watched(s, settings)


def _added(settings: Any, company: Any) -> int:
    """Users added since the last invoice, from Stripe's next invoice (Stripe only, paid)."""
    from othor import billing
    from othor.billing import seats
    from othor.billing import stripe as sb

    if not billing.on(settings) or not billing_view.on_stripe(company):
        return 0
    return seats.since_last_invoice(sb.gateway(settings), company)


def _cost(settings: Any, company: Any, ch: billing_view.Choice, now: Any) -> int | None:
    """What the picked change to a paid plan adds, asked of Stripe only when there is one to make
    that starts now."""
    from othor.billing import seats
    from othor.billing import stripe as sb

    if ch.post != "/billing/portal" or billing_view.at_renewal(company, ch.pick, ch.size, ch.cycle):
        return None
    return seats.change_cost(sb.gateway(settings), company, ch.pick, ch.size, ch.cycle, now)


def _uses(s: Any) -> tuple[str, ...]:
    """The plan features the company uses that only Scale has: an MCP key, a chosen outside
    signal (Enterprise Edition tables; absent in the open core)."""
    insp = sa.inspect(s.connection())
    got = []
    for feature, table in (("mcp", "mcp_key"), ("outside_signals", "outside_choice")):
        if insp.has_table(table) and s.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():  # noqa: S608
            got.append(feature)
    return tuple(got)


def _invoices(s: Any, settings: Any) -> list[Any]:
    from othor import billing
    from othor.core.models import BillingInvoice

    if not billing.on(settings):
        return []
    return list(
        s.scalars(sa.select(BillingInvoice).order_by(BillingInvoice.issued_at.desc()).limit(24))
    )


# --- 0.60: Stripe ------------------------------------------------------------------------------

stripe_router = APIRouter(include_in_schema=False)
CSRF = [Depends(check_csrf)]


def _go(request: Request, url: str) -> Response:
    """To Stripe's page: htmx follows HX-Redirect; a plain form follows the 303."""
    if request.headers.get("hx-request"):
        return Response(status_code=200, headers={"HX-Redirect": url})
    return RedirectResponse(url, status_code=303)


def _refuse(request: Request, o: Owner) -> Response | None:
    """Only the super admin pays or changes the plan (an admin sees the page read-only; a
    member, or a preview as one, gets a 404)."""
    if o.viewer.is_member or o.viewer.previewing:
        return not_found(request, o.site)
    if not o.viewer.is_super_admin:
        return HTMLResponse("Only the super admin can change the plan.", status_code=403)
    return None


def _trouble(request: Request) -> Response:
    """Stripe didn't answer: say so in place, never Stripe's own error text."""
    from othor.web.errors import toast

    return toast(request, "Stripe didn’t answer · try again in a minute", 502)


@stripe_router.post("/billing/checkout", dependencies=CSRF)
async def checkout(request: Request, o: Owner = Depends(signed_in)) -> Response:
    from othor.billing import stripe as sb
    from othor.core.events import record_event
    from othor.core.models import Company

    refused = _refuse(request, o)
    if refused is not None:
        return refused
    form = await request.form()
    plan, cycle, cur = (str(form.get(k) or "") for k in ("plan", "cycle", "cur"))
    size = str(form.get("size") or "")
    svc = services(request)
    if plan not in plans.PAID or cycle not in sb.CYCLES or cur not in sb.CURS:
        return HTMLResponse("Pick a plan first.", status_code=400)
    if not size.isdigit() or int(size) > plans.GROUPS[-1]:
        return HTMLResponse("Pick a size first.", status_code=400)
    group = plans.group(int(size))
    with svc.sf() as s, tenant_scope(o.company.id):
        c = s.scalars(sa.select(Company).where(Company.id == o.company.id)).one()
        if billing_view.on_stripe(c):  # a paid plan changes on Stripe's own page
            return await _portal(request, o, c, s)
        if c.plan_currency in sb.CURS:
            cur = c.plan_currency  # the currency can't change once bought
        # a paid plan is priced per user (owner, 23 Dec 2026): the checkout is for the users now
        people = int(s.scalar(sa.select(sa.func.count()).select_from(Membership)) or 0)
        gw = sb.gateway(svc.settings)
        try:
            price = gw.price_id(sb.lookup_key(plan, group, cycle, cur))
            if price is None:
                log.error("stripe: no price for a plan; run `othor admin stripe sync`")
                return _trouble(request)
            customer = sb.ensure_customer(gw, svc.settings, c, o.viewer.email, o.viewer.name)
            url = gw.checkout(
                sb.checkout_params(
                    svc.settings,
                    c,
                    customer,
                    price,
                    plan,
                    group,
                    cycle,
                    cur,
                    str(o.viewer.id),
                    users=people,
                )
            )
        except Exception:
            log.warning("stripe: checkout couldn't start")
            return _trouble(request)
        record_event(
            s, actor=o.viewer.id, action="billing.checkout_started", object_type="company",
            object_id=c.id, before=plans.snapshot(c),
            after={"plan": plan, "plan_numbers": group, "plan_cycle": cycle, "currency": cur},
            at=svc.clock(),
        )  # fmt: skip
        s.commit()
    return _go(request, url)


def _wanted(form: Any) -> tuple[str, int, str] | None:
    """The plan, size and cycle a form asks for, or None (the card row's form asks for none)."""
    from othor.billing import stripe as sb

    plan, size, cycle = (str(form.get(k) or "") for k in ("plan", "size", "cycle"))
    if plan not in plans.PAID or cycle not in sb.CYCLES or not size.isdigit():
        return None
    return (plan, plans.group(int(size)), cycle) if int(size) <= plans.GROUPS[-1] else None


async def _portal(request: Request, o: Owner, c: Any, s: Any) -> Response:
    from othor.billing import stripe as sb
    from othor.core.events import record_event

    svc = services(request)
    if not c.billing_customer_id:
        return not_found(request, o.site)
    try:
        gw = sb.gateway(svc.settings)
        # our portal configuration: plan and cycle changes only, never the quantity (People
        # sets the users; owner, 23 Dec 2026); before the first sync there is none to open
        want = _wanted(await request.form())
        now = billing_view.cycle_of(c)
        config = sb.portal_config_id(gw, "yearly" if want and want[2] == "yearly" else now)
        if config is None:
            log.error("stripe: no portal configuration; run `othor admin stripe sync`")
            return _trouble(request)
        back = svc.settings.instance_url(c.slug, "/billing")
        flow = _flow(gw, c, want, back) if want else None
        try:
            url = gw.portal(c.billing_customer_id, back, config, flow)
        except Exception:
            if flow is None:
                raise
            # Stripe won't confirm this one directly: its own page, to pick the plan there
            log.warning("stripe: the portal couldn't open at the change; opening it plain")
            url = gw.portal(c.billing_customer_id, back, config, None)
    except Exception:
        log.warning("stripe: the customer portal couldn't open")
        return _trouble(request)
    record_event(
        s, actor=o.viewer.id, action="billing.portal_opened", object_type="company",
        object_id=c.id, at=svc.clock(),
    )  # fmt: skip
    s.commit()
    return _go(request, url)


def _flow(gw: Any, c: Any, want: tuple[str, int, str], back: str) -> dict[str, Any] | None:
    """The portal straight at confirming the change picked, the users unchanged; None when there
    is nothing to change or a change already waits for the renewal."""
    from othor.billing import seats
    from othor.billing import stripe as sb

    plan, size, cycle = want
    price = gw.price_id(sb.lookup_key(plan, size, cycle, str(c.plan_currency)))
    sub = gw.subscription(str(c.billing_subscription_id))
    item = seats._item(sub)
    if price is None or sub.get("schedule") or (item.get("price") or {}).get("id") == price:
        return None
    line = {"id": item.get("id"), "price": price, "quantity": item.get("quantity")}
    return sb.change_flow(str(c.billing_subscription_id), line, back)


@stripe_router.post("/billing/portal", dependencies=CSRF)
async def portal(request: Request, o: Owner = Depends(signed_in)) -> Response:
    from othor.core.models import Company

    refused = _refuse(request, o)
    if refused is not None:
        return refused
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        c = s.scalars(sa.select(Company).where(Company.id == o.company.id)).one()
        return await _portal(request, o, c, s)


POLLS = 60  # two minutes of asking, then the page says it will catch up


@stripe_router.get("/billing/done", response_class=HTMLResponse)
def done(
    request: Request, session: str = "", n: int = 0, o: Owner = Depends(signed_in)
) -> Response:
    svc = services(request)
    if o.viewer.is_member:
        return not_found(request, o.site)
    d = _done_view(svc, o, session[:255], n)
    return page(request, "pages/billing_done.html", {**shell_ctx(o, "billing"), "d": d})


def _done_view(svc: Any, o: Owner, session: str, n: int) -> dict[str, Any]:
    """Where the purchase stands: Stripe told us (the plan is set), Stripe took the payment but
    hasn't told us yet, or not yet either."""
    from othor.billing import stripe as sb
    from othor.core.models import BillingEvent, Company

    with svc.sf() as s, tenant_scope(o.company.id):
        seen = s.scalars(
            sa.select(BillingEvent.id).where(
                BillingEvent.kind == "checkout.session.completed",
                BillingEvent.object_id == session,
                BillingEvent.company_id == o.company.id,
            )
        ).first()
        c = s.scalars(sa.select(Company).where(Company.id == o.company.id)).one()
        pl = plans.of(c, svc.settings)
    if seen is not None and pl.plan in plans.PAID:
        lines = [
            billing_view.users_line(plans.users(pl.plan, pl.numbers)),
            billing_view.tokens_line(plans.tokens(pl.plan, pl.numbers) or 0),
            *(plans.ADDS[plans.GROWTH] if pl.plan in plans.PAID else []),
            *(plans.ADDS[plans.SCALE] if pl.plan == plans.SCALE else []),
        ]
        return {
            "done": True, "poll": "", "head": "Payment received",
            "title": f"You’re on {pl.name}", "sub": "Here is what changed:", "lines": lines,
        }  # fmt: skip
    paid = slow = False
    if session:
        try:
            got = sb.gateway(svc.settings).session(session)
            mine = str((got.get("metadata") or {}).get("company_id")) == str(o.company.id)
            paid = mine and got.get("payment_status") in ("paid", "no_payment_required")
            slow = mine and not paid and got.get("status") == "complete"
        except Exception:
            paid = slow = False
    poll = f"/billing/done?session={session}&n={n + 1}" if session and n < POLLS else ""
    if slow:  # a payment method that takes days: nothing to wait for on this page
        poll = ""
    if paid:
        title, sub = "Payment received; switching your plan…", "This takes a few seconds."
    elif poll:
        title, sub = "Waiting for Stripe to confirm your payment…", "This takes a few seconds."
    elif slow:
        title = "Your plan switches as soon as the payment clears"
        sub = "Some ways to pay take a few days. Nothing changes until then."
    else:
        title = "Your plan switches as soon as Stripe confirms the payment"
        sub = "Open Billing & plans again in a minute to see it."
    return {
        "done": not poll, "poll": poll, "head": "Your payment", "title": title, "sub": sub,
        "lines": [],
    }  # fmt: skip


@stripe_router.post("/billing/stripe")
async def stripe_webhook(request: Request) -> Response:
    """Stripe's webhook: on any host (othor.ai's root included); the company comes from the
    event. A wrong signature is refused, nothing stored."""
    from othor.billing import events

    svc = services(request)
    payload = await request.body()
    try:
        got = events.handle(
            svc.sf, svc.settings, svc.relay, payload, request.headers.get("stripe-signature"),
            svc.clock(),
        )  # fmt: skip
    except events.BadSignature:
        return JSONResponse({"error": "bad signature"}, status_code=400)
    return JSONResponse({"result": got})
