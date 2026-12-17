# SPDX-License-Identifier: Apache-2.0
"""The free trial of a company that signed itself up (open sign-up, owner 16 Nov 2026).

`company.trial_ends_at` is set at sign-up when `OTHOR_SIGNUP=open` and `OTHOR_TRIAL_DAYS` > 0
(othor.ai: 14). From the worker's minute loop: 3 days before the end, one email to every member
(how to continue; download the data first if they want a copy); at the end, the company is
closed exactly as Delete company closes it (`closing.close`, actor "trial"): runs, briefs,
sign-in and links stop, the sources' credentials are deleted, and the existing purge removes it
for good 30 days later (`purging`, with its own reminder). `othor admin trial` extends or ends a
trial; `othor admin reopen` brings back a closed one before its purge date.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core.config import Settings
from othor.core.events import record_platform_event
from othor.core.models import Company

REMIND_BEFORE = dt.timedelta(days=3)
WELCOME_RETRY = dt.timedelta(days=1)  # the trial-started email, retried for a day after sign-up
ACTOR = "trial"


def _utc(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


def _on(c: Company, t: dt.datetime) -> str:
    from othor.core import fmt
    from othor.core.localtime import local_date

    return fmt.day_month_year(local_date(c, t))


def _mail(s: Session, c: Company, relay: Any, build: Any) -> int:
    from othor.closing import members
    from othor.core.tenancy import tenant_scope
    from othor.mail.relay import MailSendError

    with tenant_scope(c.id):
        people = members(s)
    sent = 0
    for to, _name in people:
        try:
            relay.send(build(to))
            sent += 1
        except MailSendError:
            pass
    return sent


def welcome(
    sf: sessionmaker[Session], settings: Settings, relay: Any, company_id: Any, to: str | None,
    now: dt.datetime,
) -> bool:  # fmt: skip
    """0.58: the trial-started email, once, to the person who signed up, at sign-up. Only on the
    website's install (`OTHOR_PUBLIC_SITE`) with open sign-up and a trial; from the app's usual
    sender on the default stream. Logged (`mail.trial_started`), so it never repeats; a relay
    that refuses it doesn't stop the sign-up, and the worker's tick tries again for a day for
    companies created since `OTHOR_NURTURE_SINCE` (`to` None: the person who signed up)."""
    import logging

    from othor.closing import KEEP_FOR
    from othor.core.models import PlatformEvent
    from othor.core.tenancy import system_scope
    from othor.mail.messages import trial_started
    from othor.mail.relay import MailSendError

    if not (settings.public_site and settings.signup == "open" and settings.trial_days > 0):
        return False

    def count(s: Session, action: str) -> int:
        q = sa.select(sa.func.count()).where(
            PlatformEvent.action == action, PlatformEvent.object_id == str(company_id)
        )
        return int(s.scalar(q) or 0)

    with sf() as s, system_scope("trials: the trial-started email"):
        # the claim, under the company row's lock (Postgres; SQLite writes one at a time): a
        # second sender waits, then sees it, so there are never two copies. A failed send adds
        # `mail.trial_not_sent` (events are append-only), which frees the claim for a retry.
        c = s.scalars(sa.select(Company).where(Company.id == company_id).with_for_update()).first()
        if c is None or c.trial_ends_at is None:
            return False
        if count(s, "mail.trial_started") > count(s, "mail.trial_not_sent"):
            return False
        if to is None:
            from othor.core.tenancy import tenant_scope
            from othor.nurture import signer_up

            with tenant_scope(c.id):
                person = signer_up(s)
            if person is None:
                return False
            to = person.email
        ends = _utc(c.trial_ends_at)
        msg = trial_started(
            to=to, company_name=c.name, slug=c.slug, ends_on=_on(c, ends),
            purge_on=_on(c, ends + KEEP_FOR), days=settings.trial_days, settings=settings,
        )  # fmt: skip
        record_platform_event(
            s, actor=ACTOR, action="mail.trial_started", object_type="company", object_id=c.id,
            after={"ends_on": _on(c, ends)}, at=now,
        )  # fmt: skip
        s.commit()
    try:
        relay.send(msg)
    except MailSendError as e:
        logging.getLogger("othor.trials").warning(
            "trial-started email not sent: %s", type(e).__name__
        )
        with sf() as s:
            record_platform_event(
                s, actor=ACTOR, action="mail.trial_not_sent", object_type="company",
                object_id=company_id, after={"reason": type(e).__name__}, at=now,
            )  # fmt: skip
            s.commit()
        return False
    return True


def remind(s: Session, settings: Settings, relay: Any, c: Company, now: dt.datetime) -> int:
    assert c.trial_ends_at is not None
    ends = _on(c, c.trial_ends_at)
    from othor import plans
    from othor.mail.messages import trial_reminder, trial_reminder_plans

    if plans.billing_on(settings):
        trial = plans.name(c.plan or plans.TRIAL_PLAN, c.plan_numbers or plans.TRIAL_NUMBERS)

        def build(to: str) -> Any:
            return trial_reminder_plans(
                to=to, company_name=c.name, slug=c.slug, ends_on=ends, trial_name=trial,
                settings=settings,
            )  # fmt: skip
    else:

        def build(to: str) -> Any:
            return trial_reminder(
                to=to, company_name=c.name, slug=c.slug, ends_on=ends, settings=settings
            )

    sent = _mail(s, c, relay, build)
    c.trial_reminded_at = now
    record_platform_event(
        s, actor=ACTOR, action="mail.trial_reminder", object_type="company", object_id=c.id,
        after={"sent": sent, "ends_on": ends}, at=now,
    )  # fmt: skip
    return sent


def end(
    s: Session, settings: Settings, relay: Any, auth: Any, c: Company, now: dt.datetime
) -> None:
    from othor import plans

    if plans.billing_on(settings):
        to_free(s, settings, relay, c, now)
        return
    from othor import closing
    from othor.core.tenancy import tenant_scope
    from othor.mail.messages import trial_ended

    assert c.trial_ends_at is not None
    ended = auth.end_company(c.id) if auth is not None else 0
    with tenant_scope(c.id):
        done = closing.close(s, c, actor=ACTOR, now=now, sessions_ended=ended)
    _mail(
        s, c, relay,
        lambda to: trial_ended(
            to=to, company_name=c.name, slug=c.slug, ended_on=_on(c, c.trial_ends_at or now),
            purge_on=_on(c, done.purge_after), settings=settings,
        ),
    )  # fmt: skip


def to_free(s: Session, settings: Settings, relay: Any, c: Company, now: dt.datetime) -> None:
    """Plans (owner, 16 Dec 2026): the trial ends on Free instead of closing the company. Nothing
    is deleted; Free's limits apply from now (othor.plans)."""
    from othor import plans
    from othor.mail.messages import trial_ended_plans

    trial = plans.name(c.plan or plans.TRIAL_PLAN, c.plan_numbers or plans.TRIAL_NUMBERS)
    ended_on = _on(c, c.trial_ends_at or now)
    before = plans.to_free(c)
    c.trial_ends_at = None
    from othor.core.events import record_event
    from othor.core.tenancy import tenant_scope

    with tenant_scope(c.id):
        record_event(
            s, actor=ACTOR, action="plan.trial_ended", object_type="company", object_id=c.id,
            before=before, after=plans.snapshot(c), at=now,
        )  # fmt: skip
    _mail(
        s, c, relay,
        lambda to: trial_ended_plans(
            to=to, company_name=c.name, slug=c.slug, ended_on=ended_on, trial_name=trial,
            settings=settings,
        ),
    )  # fmt: skip


def tick(
    sf: sessionmaker[Session], settings: Settings, relay: Any, auth: Any, now: dt.datetime
) -> int:
    """Every minute in the worker: reminders 3 days before, the close at the end. Returns the
    trials ended."""
    from othor.core.tenancy import system_scope

    with sf() as s, system_scope("trials: companies on a free trial"):
        due = [
            (c.id, c.trial_ends_at, c.trial_reminded_at, c.created_at)
            for c in s.scalars(
                sa.select(Company).where(
                    Company.trial_ends_at.is_not(None), Company.deleted_at.is_(None)
                )
            )
        ]
    ended = 0
    for cid, ends_at, reminded, created in due:
        if ends_at is None:
            continue
        since = settings.nurture_since  # no surprise emails at deploy: new trials only
        recent = created is not None and now - _utc(created) < WELCOME_RETRY
        if recent and since is not None and _utc(created) >= since:
            welcome(sf, settings, relay, cid, None, now)  # once: a sign-up's send that failed
        if now >= ends_at:
            with sf() as s, system_scope("trials: end one trial"):
                c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
                if c.deleted_at is None:
                    end(s, settings, relay, auth, c, now)
                    s.commit()
                    ended += 1
        elif reminded is None and now >= ends_at - REMIND_BEFORE:
            with sf() as s, system_scope("trials: remind one trial"):
                c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
                remind(s, settings, relay, c, now)
                s.commit()
    return ended
