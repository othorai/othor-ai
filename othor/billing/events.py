# SPDX-License-Identifier: Apache-2.0
"""Stripe's webhook, `POST /billing/stripe` (0.60): what Stripe tells us, applied once.

- The signature is checked with `OTHOR_STRIPE_WEBHOOK_SECRET` before anything is read; a wrong
  or missing one is refused (400), nothing stored.
- Each event id for a company is stored once (`billing_event`) in the same transaction as its
  change, so a delivery Stripe repeats is applied once and a failed one is retried by Stripe. An
  event naming no company of ours is answered and not stored.
- The company comes from the event (our metadata: the company's id; else the Stripe customer we
  made for it), never from the host the request came to.
- Each change of plan writes an audit event, actor "stripe", with before and after:
  `billing.subscribed`, `billing.changed`, `billing.payment_failed`, `billing.canceled`.
- The subscription's quantity is the users paid for (`company.billing_seats`, per-user billing,
  owner 23 Dec 2026), read from `customer.subscription.created` and `.updated`.
- A failed payment: a banner for admins and one email to the super admin; 7 days on, still
  unpaid, the company moves to Free (`overdue`). Nothing is deleted.

Events are read in the shape of API version 2025-12-15.clover (`othor.billing.stripe.API_VERSION`),
with the older places as a fallback.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor import plans
from othor.billing import stripe as sb
from othor.core.events import record_event
from othor.core.models import AppUser, BillingEvent, BillingInvoice, Company, Membership

log = logging.getLogger(__name__)

ACTOR = "stripe"
GRACE = dt.timedelta(days=7)  # owner decision 3: 7 days unpaid, then Free
TOLERANCE_S = 300
HANDLED = frozenset(
    {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.async_payment_failed",
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
        "invoice.paid",
        "invoice.payment_failed",
    }
)


# the two Checkout events that can start a paid plan, and what Stripe must say about the money
STARTS = ("checkout.session.completed", "checkout.session.async_payment_succeeded")
SETTLED = ("paid", "no_payment_required")


class BadSignature(Exception):
    """The request isn't from Stripe (or not for this endpoint)."""


def verify(payload: bytes, header: str | None, secret: str) -> dict[str, Any]:
    """The event, once its signature is right. Stripe's own check (HMAC-SHA256 over the
    timestamp and body, within 5 minutes); no network."""
    import stripe as stripe_lib

    if not secret or not header:
        raise BadSignature
    try:
        stripe_lib.WebhookSignature.verify_header(
            payload.decode("utf-8"), header, secret, TOLERANCE_S
        )
        event = json.loads(payload)
    except (stripe_lib.SignatureVerificationError, ValueError, UnicodeDecodeError) as e:
        raise BadSignature from e
    if not isinstance(event, dict) or not event.get("id") or not event.get("type"):
        raise BadSignature
    return event


def snapshot(c: Company) -> dict[str, Any]:
    failed = c.billing_failed_at
    return {
        **plans.snapshot(c),
        "plan_currency": c.plan_currency,
        "seats": c.billing_seats,
        "billing_failed_at": failed.isoformat() if failed else None,
    }


def _ts(v: Any) -> dt.datetime | None:
    return dt.datetime.fromtimestamp(int(v), dt.UTC) if isinstance(v, int | float) else None


def _id(v: Any) -> str | None:
    """An id, whether Stripe sent it bare or expanded."""
    if isinstance(v, dict):
        v = v.get("id")
    return str(v) if v else None


def _meta(obj: dict[str, Any]) -> dict[str, Any]:
    meta = dict(obj.get("metadata") or {})
    parent = (obj.get("parent") or {}).get("subscription_details") or {}  # clover invoice
    return {**(parent.get("metadata") or {}), **meta}


def _sub_of(obj: dict[str, Any]) -> str | None:
    parent = (obj.get("parent") or {}).get("subscription_details") or {}
    return _id(parent.get("subscription")) or _id(obj.get("subscription"))


def _company(s: Session, obj: dict[str, Any]) -> Company | None:
    from othor.core.tenancy import system_scope

    meta = _meta(obj)
    with system_scope("stripe webhook: which company"):
        raw = meta.get("company_id") or obj.get("client_reference_id")
        try:
            key = uuid.UUID(str(raw)) if raw else None
        except ValueError:
            key = None
        if key is not None:
            c = s.scalars(sa.select(Company).where(Company.id == key)).first()
            if c is not None:
                return c
        customer = _id(obj.get("customer"))
        if customer:
            return s.scalars(
                sa.select(Company).where(Company.billing_customer_id == customer)
            ).first()
    return None


def _item(sub: dict[str, Any]) -> dict[str, Any]:
    items = ((sub.get("items") or {}).get("data")) or [{}]
    return items[0] or {}


def _plan_of(sub: dict[str, Any]) -> tuple[str, int, str, str] | None:
    """The plan a subscription is for, from its price's lookup key (portal changes included)."""
    price = _item(sub).get("price") or {}
    return sb.parse_key(price.get("lookup_key") if isinstance(price, dict) else None)


def _renews(sub: dict[str, Any]) -> dt.datetime | None:
    return _ts(_item(sub).get("current_period_end")) or _ts(sub.get("current_period_end"))


def _card(c: Company, pm: Any) -> None:
    card = (pm or {}).get("card") if isinstance(pm, dict) else None
    if card:
        c.billing_card_brand = str(card.get("brand") or "")[:16] or None
        c.billing_card_last4 = str(card.get("last4") or "")[:4] or None


def _card_from_stripe(settings: Any, c: Company, sub_id: str | None) -> dict[str, Any]:
    """The card on the subscription (brand and last four only), asked of Stripe; a failure
    leaves the old one shown and never stops the event. Returns the subscription read."""
    if not sub_id:
        return {}
    try:
        sub: dict[str, Any] = sb.gateway(settings).subscription(sub_id)
    except Exception:
        log.warning("stripe: the card couldn't be read")
        return {}
    _card(c, sub.get("default_payment_method"))
    return sub


def _set_plan(c: Company, plan: str, group: int, cycle: str, cur: str) -> None:
    c.plan = plan
    c.plan_numbers = plans.group(group)
    c.plan_cycle = cycle
    c.plan_currency = cur
    c.plan_until = None
    c.trial_ends_at = None  # a paid plan ends a trial


def _to_free(c: Company) -> None:
    plans.to_free(c)
    c.plan_cycle = None
    c.billing_seats = None
    c.billing_subscription_id = None
    c.billing_renews_at = None
    c.billing_failed_at = None


def _owner(s: Session) -> tuple[str, str] | None:
    row = s.execute(
        sa.select(AppUser.email, AppUser.name)
        .join(Membership, Membership.user_id == AppUser.id)
        .where(Membership.role == "owner")
    ).first()
    return (str(row[0]), str(row[1] or "")) if row else None


def _mail_failed(s: Session, settings: Any, relay: Any, c: Company) -> None:
    from othor.mail.messages import payment_failed
    from othor.mail.relay import MailSendError

    who = _owner(s)
    if who is None or relay is None or c.billing_failed_at is None:
        return
    try:
        relay.send(
            payment_failed(
                to=who[0],
                company_name=c.name,
                slug=c.slug,
                plan_name=plans.name(c.plan or "", c.plan_numbers or 0),
                by=pay_by(c),
                settings=settings,
            )
        )
    except MailSendError:
        log.warning("stripe: the payment-failed email couldn't be sent")


def pay_by(c: Company) -> str:
    """The last day to pay before the move to Free ("24 Dec")."""
    from othor.core import fmt
    from othor.core.localtime import local_date

    failed = c.billing_failed_at
    if failed is None:
        return ""
    return fmt.day_month(local_date(c, failed + GRACE))


def apply(s: Session, settings: Any, relay: Any, event: dict[str, Any], now: dt.datetime) -> str:
    """One verified event, applied once. Returns what happened, for the log (no values)."""
    from othor.core.tenancy import system_scope, tenant_scope

    eid, kind = str(event["id"]), str(event["type"])
    obj = ((event.get("data") or {}).get("object")) or {}
    with system_scope("stripe webhook: seen before?"):
        if s.scalars(sa.select(BillingEvent.id).where(BillingEvent.stripe_id == eid)).first():
            return "already"
    c = _company(s, obj) if kind in HANDLED else None
    if c is None:
        return "ignored"  # not one of ours: answered, not stored
    with tenant_scope(c.id):
        s.add(
            BillingEvent(
                company_id=c.id,
                workspace_id=c.id,
                stripe_id=eid,
                kind=kind[:64],
                object_id=_id(obj.get("id")),
                created_at=now,
            )
        )
        s.flush()
    before = snapshot(c)
    action = ""
    if kind == "checkout.session.async_payment_failed":
        return "ignored"  # nothing was given for it, so there is nothing to take back
    if kind in STARTS:
        if obj.get("payment_status") not in SETTLED:
            return "waiting"  # a slow payment method: the plan starts when the money arrives
        meta = _meta(obj)
        key = (
            sb.parse_key(
                sb.lookup_key(
                    meta.get("plan", ""),
                    int(meta.get("group") or 0),
                    meta.get("cycle", ""),
                    meta.get("cur", ""),
                )
            )
            if str(meta.get("group") or "").isdigit()
            else None
        )
        if key is None:
            return "ignored"
        c.billing_customer_id = _id(obj.get("customer")) or c.billing_customer_id
        c.billing_subscription_id = _id(obj.get("subscription")) or c.billing_subscription_id
        # the plan bought is the subscription's own price: the buyer may have switched to yearly on
        # Stripe's page (owner, 24 Dec 2026), and the metadata was written before that
        sub = _card_from_stripe(settings, c, c.billing_subscription_id)
        _set_plan(c, *(_plan_of(sub) or key))
        c.billing_renews_at = _renews(sub) or c.billing_renews_at
        if str(meta.get("users") or "").isdigit():  # the people at checkout (23 Dec 2026)
            c.billing_seats = int(meta["users"])
        c.billing_failed_at = None
        action = "billing.subscribed"
    elif kind in ("customer.subscription.created", "customer.subscription.updated"):
        sub_id = _id(obj.get("id"))
        status = obj.get("status")
        if sub_id != c.billing_subscription_id:
            # an old subscription, or a new one whose payment hasn't cleared (Stripe can call it
            # active before the money arrives): only a paid checkout starts a plan
            return "ignored"
        if status in ("canceled", "incomplete_expired"):
            _to_free(c)
            action = "billing.canceled"
        else:
            key = _plan_of(obj)
            if key is not None and status in ("active", "trialing", "past_due"):
                c.billing_subscription_id = sub_id
                _set_plan(c, *key)
                # the users paid for: the subscription's quantity (owner, 23 Dec 2026)
                qty = _item(obj).get("quantity")
                if isinstance(qty, int) and qty > 0:
                    c.billing_seats = qty
            c.billing_renews_at = _renews(obj) or c.billing_renews_at
            pm = obj.get("default_payment_method")
            if isinstance(pm, dict):
                _card(c, pm)
            elif pm:
                _card_from_stripe(settings, c, sub_id)
            action = "billing.changed"
    elif kind == "customer.subscription.deleted":
        if _id(obj.get("id")) != c.billing_subscription_id:
            return "ignored"
        if c.plan in plans.PAID:
            _to_free(c)
        action = "billing.canceled"
    elif kind == "invoice.paid":
        _invoice(s, c, obj)
        c.billing_failed_at = None
        action = "billing.changed"
    elif kind == "invoice.payment_failed":
        if c.billing_subscription_id is None or (_sub_of(obj) or c.billing_subscription_id) != (
            c.billing_subscription_id
        ):
            return "ignored"  # a first payment that never cleared: no plan was given for it
        # Stripe can deliver a failed attempt after the same invoice was paid.
        invoice_id = _id(obj.get("id"))
        if invoice_id:
            with tenant_scope(c.id):
                if _paid_invoice_exists(s, invoice_id):
                    return "ignored"
        if c.billing_failed_at is None and c.plan in plans.PAID:
            c.billing_failed_at = now
            with tenant_scope(c.id):
                _mail_failed(s, settings, relay, c)
        action = "billing.payment_failed"
    after = snapshot(c)
    if after != before or (action == "billing.subscribed"):
        with tenant_scope(c.id):
            record_event(
                s,
                actor=ACTOR,
                action=action,
                object_type="company",
                object_id=c.id,
                before=before,
                after={**after, "stripe_event": kind},
                at=now,
            )
        return action
    return "unchanged"


def _paid_invoice_exists(s: Session, stripe_id: str) -> bool:
    return (
        s.scalar(sa.select(BillingInvoice.id).where(BillingInvoice.stripe_id == stripe_id))
        is not None
    )


def _invoice(s: Session, c: Company, obj: dict[str, Any]) -> None:
    from othor.core.tenancy import tenant_scope

    sid = _id(obj.get("id"))
    if not sid:
        return
    taxes = obj.get("total_taxes")
    if isinstance(taxes, list):
        tax = sum(int(t.get("amount") or 0) for t in taxes)
    else:
        tax = int(obj.get("tax") or 0)
    total = int(obj.get("total") or obj.get("amount_paid") or 0)
    amount = int(obj.get("total_excluding_tax") or obj.get("subtotal") or (total - tax))
    paid = _ts((obj.get("status_transitions") or {}).get("paid_at")) or _ts(obj.get("created"))
    with tenant_scope(c.id):
        if _paid_invoice_exists(s, sid):
            return
        s.add(
            BillingInvoice(
                company_id=c.id,
                workspace_id=c.id,
                stripe_id=sid,
                issued_at=paid or dt.datetime.now(dt.UTC),
                plan=c.plan,
                plan_numbers=c.plan_numbers,
                plan_cycle=c.plan_cycle,
                currency=str(obj.get("currency") or c.plan_currency or "inr").lower()[:3],
                amount=amount,
                tax=tax,
                total=total,
                pdf_url=str(obj.get("invoice_pdf") or "")[:1000] or None,
            )
        )
        s.flush()


def handle(
    sf: sessionmaker[Session],
    settings: Any,
    relay: Any,
    payload: bytes,
    header: str | None,
    now: dt.datetime,
) -> str:
    """The webhook: verify, then apply in one transaction (a failure rolls back; Stripe
    retries). Raises BadSignature when the request isn't Stripe's."""
    event = verify(payload, header, settings.stripe_webhook_secret.get_secret_value())
    with sf() as s:
        try:
            got = apply(s, settings, relay, event, now)
            s.commit()
        except sa.exc.IntegrityError:  # the same event at the same moment: applied by the other
            s.rollback()
            got = "already"
    log.info("stripe event", extra={"kind": event.get("type"), "result": got})
    return got


def overdue(sf: sessionmaker[Session], settings: Any, now: dt.datetime) -> int:
    """Every minute in the worker (billing on Stripe only): a company whose payment failed 7
    days ago and is still unpaid moves to Free; its Stripe subscription is canceled. Nothing is
    deleted. Returns how many moved."""
    from othor import billing
    from othor.core.tenancy import system_scope, tenant_scope

    if not billing.on(settings):
        return 0
    with sf() as s, system_scope("billing: payments failed a week ago"):
        due = list(
            s.scalars(
                sa.select(Company.id).where(
                    Company.billing_failed_at.is_not(None),
                    Company.billing_failed_at <= now - GRACE,
                    Company.deleted_at.is_(None),
                )
            )
        )
    moved = 0
    for cid in due:
        with sf() as s, system_scope("billing: move one company to Free"):
            c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            sub = c.billing_subscription_id
            before = snapshot(c)
            _to_free(c)
            with tenant_scope(c.id):
                record_event(
                    s,
                    actor=ACTOR,
                    action="billing.canceled",
                    object_type="company",
                    object_id=c.id,
                    before=before,
                    after={**snapshot(c), "why": "unpaid"},
                    at=now,
                )
            s.commit()
            moved += 1
        if sub:
            try:
                sb.gateway(settings).cancel(sub)
            except Exception:
                log.warning("stripe: an unpaid subscription couldn't be canceled")
    return moved
