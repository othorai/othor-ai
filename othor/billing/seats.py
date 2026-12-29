# SPDX-License-Identifier: Apache-2.0
"""Seats on Stripe (owner, 23 Dec 2026; docs/plans/app-plans-billing.md "Seats on Stripe"): a paid
plan is priced per user, and the users are the company's people. People is the only place they are
managed; nothing asks for a number of users.

- Someone joins or leaves (`changed`, called after the People change is committed): the Stripe
  subscription's quantity is set to the company's people now, with Stripe's prorations (an added
  user is charged for the rest of the period: on the next invoice of a monthly plan, at once on a
  yearly one, `stripe.prorate`, owner 24 Dec 2026; a removed one is a credit on the next invoice,
  never a cash refund). The quantity is set, not added to, and each change carries an idempotency
  key, so a retry is applied once; the key counts the changes before it, so the same step made
  again the same day (1 to 2, back, 1 to 2) is a new change to Stripe.
- The plan's size follows the numbers watched (`tick`): a bigger size at once, prorated; a smaller
  one at the next renewal through a Stripe subscription schedule, never mid-period (owner, 23 Dec
  2026, as Slack and Notion). The quantity is unchanged either way.
- Every minute (`tick`, the worker) a company whose paid users differ from its people is set
  again, so a change that couldn't reach Stripe is retried.
- Each change writes an event (actor, before, after): `billing.seats`, `billing.resized`.

Only where `OTHOR_BILLING=stripe`; a self-hosted install never calls this.
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor import billing, plans
from othor.billing import stripe as sb
from othor.core.events import record_event
from othor.core.models import Company, Membership

log = logging.getLogger(__name__)

SYSTEM = "othor"  # the actor of a change the worker makes


def people(s: Session) -> int:
    """The company's people (super admin, admins and members), in the session's tenant scope."""
    return int(s.scalar(sa.select(sa.func.count()).select_from(Membership)) or 0)


def paying(c: Any) -> bool:
    """On a paid plan through a Stripe subscription."""
    return bool(getattr(c, "billing_subscription_id", None)) and c.plan in plans.PAID


def _made(s: Session, company_id: uuid.UUID, action: str) -> int:
    """How many such changes the company has had: part of the next one's idempotency key."""
    from othor.core.models import Event

    return int(
        s.scalar(
            sa.select(sa.func.count())
            .select_from(Event)
            .where(Event.action == action, Event.object_id == str(company_id))
        )
        or 0
    )


def change_cost(gw: Any, c: Any, plan: str, size: int, cycle: str, at: dt.datetime) -> int | None:
    """What moving to this plan now adds, in paise or cents before tax, as Stripe works it out;
    nothing changes. On a monthly plan: the rest of this period's difference, on the next
    invoice. On a yearly plan, or a change of cycle: what is charged at once. None when Stripe
    doesn't answer."""
    now = str(getattr(c, "plan_cycle", None) or "monthly")
    try:
        price = gw.price_id(sb.lookup_key(plan, size, cycle, str(c.plan_currency)))
        sub = gw.subscription(str(c.billing_subscription_id))
        if price is None or sub.get("schedule"):
            return None
        item = _item(sub)
        t = int(at.timestamp())
        inv = gw.preview_change(
            str(c.billing_customer_id),
            str(c.billing_subscription_id),
            {"id": item.get("id"), "price": price, "quantity": item.get("quantity")},
            sb.prorate(cycle),
            t,
        )
        lines = (inv.get("lines") or {}).get("data") or []
    except Exception:
        log.warning("stripe: a plan change couldn't be previewed")
        return None
    if cycle == now == "monthly":  # this change's own lines, not the next period's price
        lines = [x for x in lines if int((x.get("period") or {}).get("start") or 0) == t]
    return sum(int(x.get("amount") or 0) for x in lines)


def _item(sub: dict[str, Any]) -> dict[str, Any]:
    items = ((sub.get("items") or {}).get("data")) or [{}]
    return items[0] or {}


def changed(
    sf: sessionmaker[Session], settings: Any, company_id: uuid.UUID, actor: Any, now: dt.datetime,
    why: str,
) -> str:  # fmt: skip
    """Set the subscription's quantity to the company's people now. Returns what happened (no
    values): "off", "unpaid", "same", "set" or "failed" (the worker tries again)."""
    from othor.core.tenancy import system_scope, tenant_scope

    if not billing.on(settings):
        return "off"
    with sf() as s, system_scope("billing: seats"):
        c = s.scalars(sa.select(Company).where(Company.id == company_id)).one()
        if not paying(c):
            return "unpaid"
        with tenant_scope(c.id):
            n = max(people(s), 1)
            k = _made(s, c.id, "billing.seats")
        sub_id, cycle = str(c.billing_subscription_id), c.plan_cycle
    gw = sb.gateway(settings)
    try:
        item = _item(gw.subscription(sub_id))
        had = int(item.get("quantity") or 0)
        prorate = sb.prorate(cycle, more=n > had)
        if had != n:
            gw.update_subscription(
                sub_id,
                {"items": [{"id": item.get("id"), "quantity": n}], "proration_behavior": prorate},
                key=f"othor-seats-{sub_id}-{had}-{n}-{k}",
            )
    except Exception:
        log.warning("stripe: the users couldn't be updated; the worker will try again")
        return "failed"
    with sf() as s, system_scope("billing: seats"):
        c = s.scalars(sa.select(Company).where(Company.id == company_id)).one()
        c.billing_seats = n
        if had != n:
            with tenant_scope(c.id):
                record_event(
                    s, actor=actor, action="billing.seats", object_type="company", object_id=c.id,
                    before={"seats": had}, after={"seats": n, "why": why, "proration": prorate},
                    at=now,
                )  # fmt: skip
        s.commit()
    return "set" if had != n else "same"


def watched(s: Session, settings: Any) -> int | None:
    """Numbers watched, from the last night's sealed series (`figures.numbers_watched`); None
    before the first night."""
    from othor.engine.store import RunFiles
    from othor.web import run_cache
    from othor.web.home_view import latest_run

    run = latest_run(s)
    if run is None:
        return None
    return run_cache.numbers_watched(RunFiles(settings.runs_dir(run.company_id), run.id).series)


def _pending(s: Session, company_id: uuid.UUID) -> int | None:
    """The smaller size a downgrade waits to apply at the period's end (the last `billing.resized`
    says so), or None."""
    from othor.core.models import Event

    last = s.scalars(
        sa.select(Event)
        .where(Event.action == "billing.resized", Event.object_id == str(company_id))
        .order_by(Event.at.desc())
    ).first()
    after = (last.after or {}) if last is not None else {}
    return int(after["to"]) if after.get("when") == "period_end" else None


def resize(
    sf: sessionmaker[Session], settings: Any, company_id: uuid.UUID, now: dt.datetime
) -> str:
    """The plan's size follows the numbers watched, the Slack and Notion way (owner, 23 Dec 2026):
    a bigger size at once, prorated (`when` "now"); a smaller one at the next renewal, never
    mid-period, through a Stripe subscription schedule (`when` "period_end"; undone, `when`
    "cancelled", if the count grows back first). The quantity never changes here. Above the
    largest size it stays (more is Enterprise's, a conversation). Returns "same", "resized",
    "scheduled", "cancelled", "unpaid" or "failed"."""
    from othor.core.tenancy import system_scope, tenant_scope

    with sf() as s, system_scope("billing: size"):
        c = s.scalars(sa.select(Company).where(Company.id == company_id)).one()
        if not paying(c) or c.billing_failed_at is not None:
            return "unpaid"
        with tenant_scope(c.id):
            n = watched(s, settings)
            pending = _pending(s, c.id)
            k = _made(s, c.id, "billing.resized")
        size = int(c.plan_numbers or 0)
        if pending is not None and pending >= size:
            pending = None  # applied at the renewal (Stripe's update set the size)
        if n is None or n > plans.GROUPS[-1]:
            return "same"
        target = plans.group(n)
        if target == size and pending is None:
            return "same"
        if target < size and pending == target:
            return "same"  # already waiting for the renewal
        plan, cycle, cur = str(c.plan), str(c.plan_cycle or "monthly"), str(c.plan_currency)
        sub_id = str(c.billing_subscription_id)
    gw = sb.gateway(settings)
    try:
        sub = gw.subscription(sub_id)
        item = _item(sub)
        raw = sub.get("schedule")
        schedule = str(raw.get("id") if isinstance(raw, dict) else raw) if raw else None
        if schedule and target >= size:
            # the count grew back (or past): the waiting downgrade is undone first
            gw.release_schedule(schedule, key=f"othor-unsize-{sub_id}-{pending}-{target}-{k}")
        if target == size:
            when, result = "cancelled", "cancelled"
        else:
            price = gw.price_id(sb.lookup_key(plan, target, cycle, cur))
            if price is None:
                log.error("stripe: no price for a size; run `othor admin stripe sync`")
                return "failed"
            qty = item.get("quantity")
            if target > size:
                gw.update_subscription(
                    sub_id,
                    {
                        "items": [{"id": item.get("id"), "price": price, "quantity": qty}],
                        "proration_behavior": sb.prorate(cycle),
                    },
                    key=f"othor-size-{sub_id}-{size}-{target}-{k}",
                )
                when, result = "now", "resized"
            else:
                # a smaller size from the next period: this period as it is, then the new price
                sched = schedule or str(
                    gw.create_schedule(sub_id, key=f"othor-schedule-{sub_id}-{size}-{k}")["id"]
                )
                now_phase = (gw.schedule(sched).get("phases") or [{}])[0]
                current = (item.get("price") or {}).get("id")
                gw.update_schedule(
                    sched,
                    {
                        "end_behavior": "release",
                        "phases": [
                            {
                                "items": [{"price": current, "quantity": qty}],
                                "start_date": now_phase.get("start_date"),
                                "end_date": now_phase.get("end_date"),
                            },
                            {
                                "items": [{"price": price, "quantity": qty}],
                                "proration_behavior": "none",
                            },
                        ],
                    },
                    key=f"othor-downsize-{sub_id}-{size}-{target}-{k}",
                )
                when, result = "period_end", "scheduled"
    except Exception:
        log.warning("stripe: the size couldn't be changed; the worker will try again")
        return "failed"
    with sf() as s, system_scope("billing: size"):
        c = s.scalars(sa.select(Company).where(Company.id == company_id)).one()
        before = plans.snapshot(c)
        if when == "now":
            c.plan_numbers = target  # a smaller size is set by Stripe's update at the renewal
        after = {
            **plans.snapshot(c), "watched": n, "from": size, "to": target, "when": when,
            "proration": sb.prorate(cycle) if when == "now" else "none",
        }  # fmt: skip
        with tenant_scope(c.id):
            record_event(
                s, actor=SYSTEM, action="billing.resized", object_type="company", object_id=c.id,
                before=before, after=after, at=now,
            )  # fmt: skip
        s.commit()
    return result


def tick(sf: sessionmaker[Session], settings: Any, now: dt.datetime) -> int:
    """Every minute in the worker (Stripe only): each paying company's size and users brought in
    line with its numbers watched and its people. Returns how many changed."""
    from othor.core.tenancy import system_scope, tenant_scope

    if not billing.on(settings):
        return 0
    with sf() as s, system_scope("billing: paying companies"):
        rows = list(
            s.scalars(
                sa.select(Company).where(
                    Company.billing_subscription_id.is_not(None),
                    Company.plan.in_(plans.PAID),
                    Company.deleted_at.is_(None),
                )
            )
        )
        todo = []
        for c in rows:
            with tenant_scope(c.id):
                todo.append((c.id, c.billing_seats != max(people(s), 1)))
    done = 0
    for cid, off in todo:
        try:
            done += resize(sf, settings, cid, now) in ("resized", "scheduled", "cancelled")
            if off:
                done += changed(sf, settings, cid, SYSTEM, now, "retry") == "set"
        except Exception:
            log.warning("billing: a company's seats couldn't be checked")
    return done


def since_last_invoice(gw: Any, c: Any) -> int:
    """Users added since the last invoice, as Stripe's next invoice shows them: its proration
    lines' quantities, the new ones less the old ones (11 → 12 → 13 reads +2). 0 when there are
    none or Stripe doesn't answer."""
    if not paying(c) or not getattr(c, "billing_customer_id", None):
        return 0
    try:
        inv = gw.preview_invoice(str(c.billing_customer_id), str(c.billing_subscription_id))
    except Exception:
        log.warning("stripe: the next invoice couldn't be read")
        return 0
    n = 0
    for line in ((inv.get("lines") or {}).get("data")) or []:
        details = (line.get("parent") or {}).get("subscription_item_details") or {}
        if not (details.get("proration") or line.get("proration")):
            continue
        q = int(line.get("quantity") or 0)
        n += q if int(line.get("amount") or 0) > 0 else -q
    return max(n, 0)
