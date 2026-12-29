# SPDX-License-Identifier: Apache-2.0
"""The founder's emails to a free trial (0.57, owner 11 Dec 2026; plan
docs/plans/v0.57-setup-emails.md, "Rethink"): sales nurture, not setup help. The aim is a reply,
then a call, then a close. Seven plain-text emails from the founder (`mail/nurture_emails.py`), to
the person who signed up only, each once, at most one a day, never in the hour before or after
the company's brief time.

Which one is due (`pick`, a pure function of `State`). Day N is N calendar days after the
sign-up's date, in the company's zone (the sign-up is day 0):

| key | subject | when | and |
|---|---|---|---|
| 1 | Quick question | an hour after sign-up, within 2 days | |
| 2 | The numbers worth watching first | days 2–3 | |
| 3 | Othor AI, ChatGPT and Claude on the same data | days 4–5 | |
| 4 | How Othor AI works, for your data team | days 6–7 | |
| 5 | How each finding says how sure it is | days 8–9 | |
| 6 | A walk through your first week of briefs | days 10–11 | active and a brief made (below) |
| 6b | Now or later: your call | days 10–11 | otherwise |
| 7 | Your trial ends on <date> | day 12 to the trial's end | |
| 8 | One question about your trial | 2 days after the trial ends, while it is closed | |

Active: a sign-in or a brief link opened in the last 4 days. Only one of 6/6b goes. Email 6
says "You've had a week of briefs", so it goes only when the company has had a brief made (a
ready issue; owner, 12 Dec 2026): an active trial with no source connected yet gets 6b. Nothing
else depends on the trial's setup. Nothing goes to a
founder-led trial (the founder is already talking to them), to a company created before
`OTHOR_NURTURE_SINCE`, to a stopped company (its stop link) or to a person on `nurture_block`
(stopped, held or do-not-contact, from `othor admin nurture`). Nothing at all sends until
`OTHOR_NURTURE_FROM` and `OTHOR_NURTURE_SINCE` are set (othor.ai only; a self-hosted install
leaves them blank).

The sample track (owner, 13 Dec 2026; docs/plans/sample-signup.md), for a visitor exploring a
sample company (`company.origin == "sample"`, closed at `sample_ends_at`, 30 days after):

| key | subject | when | and |
|---|---|---|---|
| S1 | Quick question | an hour after sign-up, within 2 days | |
| S2 | Three things to look at in <sample> | days 2–3 | |
| S3 | Othor AI, ChatGPT and Claude on the same data | days 4–5 | |
| S4 | How sure is a finding? | days 6–7 | a night sealed (its test count) |
| S5 | What it takes to see your own numbers | days 9–10 | |
| S6 | Your sample closes on <date> | days 25–27 | |
| S7 | One question about the sample | 2 days after it closes, before it is deleted | |

Once the visitor sets up their own company the sample track stops (`State.own`), and the trial
track starts for the new company from that day; its email 1 is skipped if S1 went
(`State.sample_first`, from the platform event `mail.nurture.sample_first`).

No model, no customer rows: the state is the company's own metadata (sign-in times, brief link
opens, the trial's dates). "Already sent" is the event log (`mail.nurture.<key>`).
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core.config import Settings
from othor.core.crypto import InstanceKey
from othor.core.events import record_event, record_platform_event
from othor.core.models import Company, Event, NurtureBlock
from othor.core.signing import Signer

if TYPE_CHECKING:
    from othor.mail.nurture_emails import Facts

log = logging.getLogger("othor.nurture")

ACTOR = "trial"
ACTION = "mail.nurture."
STOPPED = "nurture.stopped"

FIRST_AFTER = dt.timedelta(hours=1)
FIRST_UNTIL = dt.timedelta(days=2)
ONE_A_DAY = dt.timedelta(hours=24)
RECENT = dt.timedelta(days=4)  # active: a sign-in or an open within; quiet: no sign-in within
CLOSING_AFTER = dt.timedelta(days=2)  # email 7, after the trial's end
QUIET = 60  # minutes either side of the brief time

STOP_PURPOSE = "nurture-stop"
STOP_TTL = 120 * 24 * 3600  # seconds: past a trial, its close and its purge
BLOCK_KINDS = ("stop", "hold", "dnc")


@dataclass(frozen=True)
class State:
    """One trial as the picker sees it. Times are aware; `now` is the only one that moves, so
    `--due` can ask the same state about a later time."""

    now: dt.datetime
    signed_up: dt.datetime
    trial_ends: dt.datetime
    tz: str = "Asia/Kolkata"
    brief_time: str = "06:00"
    sent: frozenset[str] = frozenset()
    last_sent: dt.datetime | None = None
    stopped: bool = False  # the company's stop link, or the person is blocked
    founder_led: bool = False
    closed: bool = False  # closed by the trial's end, not reopened
    purge_after: dt.datetime | None = None
    last_sign_in: dt.datetime | None = None  # anyone at the company
    last_open: dt.datetime | None = None  # a brief opened from its link
    has_brief: bool = (
        False  # at least one brief issue made (status ready): email 6's "week of briefs"
    )
    track: str = "trial"  # "trial" | "sample"
    own: bool = False  # sample: the visitor has set up a company of their own
    tests: int | None = None  # sample: the statistical tests of its newest sealed night (S4)
    sample_first: bool = False  # trial: S1 went to this person from their sample


def quiet(local: dt.time, brief_time: str) -> bool:
    """True within QUIET minutes of the brief time, either side, across midnight too."""
    b = dt.time.fromisoformat(brief_time)
    gap = abs((local.hour * 60 + local.minute) - (b.hour * 60 + b.minute))
    return min(gap, 24 * 60 - gap) <= QUIET


def _day(st: State, t: dt.datetime) -> int:
    """Calendar days from the sign-up's date to `t`'s, in the company's zone (sign-up: 0)."""
    z = ZoneInfo(st.tz)
    return (t.astimezone(z).date() - st.signed_up.astimezone(z).date()).days


def _recent(t: dt.datetime | None, now: dt.datetime) -> bool:
    return t is not None and now - t <= RECENT


def pick(st: State) -> str | None:
    """The one email due for this trial (or sample) now, or None."""
    now = st.now
    if st.stopped or st.founder_led:
        return None
    if quiet(now.astimezone(ZoneInfo(st.tz)).time(), st.brief_time):
        return None
    if st.last_sent is not None and now - st.last_sent < ONE_A_DAY:
        return None
    if st.track == "sample":
        return _pick_sample(st)
    sent = st.sent | ({"1"} if st.sample_first else set())
    if st.closed:
        late = st.purge_after is not None and now >= st.purge_after
        due = now >= st.trial_ends + CLOSING_AFTER and not late
        return "8" if due and "8" not in sent else None
    if now >= st.trial_ends:
        return None
    day = _day(st, now)
    if "1" not in sent and FIRST_AFTER <= now - st.signed_up < FIRST_UNTIL:
        return "1"
    for key, first in (("2", 2), ("3", 4), ("4", 6), ("5", 8)):
        if first <= day <= first + 1 and key not in sent:
            return key
    if 10 <= day <= 11 and not sent & {"6", "6b"}:
        active = _recent(st.last_sign_in, now) or _recent(st.last_open, now)
        return "6" if active and st.has_brief else "6b"
    if day >= 12 and "7" not in sent:
        return "7"
    return None


def _pick_sample(st: State) -> str | None:
    """The sample track (`trial_ends` is the day the sample closes)."""
    now, sent = st.now, st.sent
    if st.own:
        return None  # their own company's trial track has started
    if st.closed:
        late = st.purge_after is not None and now >= st.purge_after
        due = now >= st.trial_ends + CLOSING_AFTER and not late
        return "S7" if due and "S7" not in sent else None
    if now >= st.trial_ends:
        return None
    day = _day(st, now)
    if "S1" not in sent and FIRST_AFTER <= now - st.signed_up < FIRST_UNTIL:
        return "S1"
    for key, first in (("S2", 2), ("S3", 4), ("S4", 6), ("S5", 9), ("S6", 25)):
        if key == "S4" and st.tests is None:
            continue  # no sealed night yet: nothing to count
        if first <= day <= first + (2 if key == "S6" else 1) and key not in sent:
            return key
    return None


# --- the stop link ----------------------------------------------------------------------------


def stop_signer(key: InstanceKey) -> Signer:
    """The signed, expiring token behind the footer's stop link (core.signing, as the web's
    other signed tokens): it names the company only."""
    return Signer(key.subkey(uuid.UUID(int=0), "cookies"), STOP_PURPOSE)


def stop_url(settings: Settings, key: InstanceKey, company_id: uuid.UUID, now: dt.datetime) -> str:
    token = stop_signer(key).dumps({"c": str(company_id)}, now)
    return settings.instance_url(None, f"/emails/stop?t={token}")


def stop_company(key: InstanceKey, token: str, now: dt.datetime) -> uuid.UUID:
    """The company a stop token names (raises `BadSignature` when forged or expired)."""
    return uuid.UUID(str(stop_signer(key).loads(token, now, STOP_TTL)["c"]))


def stop(s: Session, c: Company, now: dt.datetime, *, via: str) -> bool:
    """Stop a company's trial emails (idempotent). True when this call stopped them."""
    from othor.core.tenancy import tenant_scope

    if c.nurture_stopped_at is not None:
        return False
    c.nurture_stopped_at = now
    with tenant_scope(c.id):
        record_event(
            s, actor=ACTOR, action=STOPPED, object_type="company", object_id=c.id,
            after={"via": via}, at=now,
        )  # fmt: skip
    return True


# --- people the emails skip (`othor admin nurture`) -------------------------------------------


def blocked(s: Session, email: str, now: dt.datetime) -> bool:
    """Stopped, on the do-not-contact list, or held until after `now`. An address has at most
    one hold: a new hold replaces the one before (`block`), so a later, shorter hold shortens it."""
    rows = s.scalars(sa.select(NurtureBlock).where(NurtureBlock.email == email.strip().lower()))
    for b in rows:
        if b.kind in ("stop", "dnc"):
            return True
        if b.kind == "hold" and (b.until is None or (_aware(b.until) or now) > now):
            return True
    return False


def unhold(s: Session, email: str, now: dt.datetime) -> int:
    """Lift every hold on one address (an operator's command); a stop or the do-not-contact list
    stays. Writes a platform event when there was one. Returns how many were lifted."""
    e = email.strip().lower()
    rows = list(
        s.scalars(
            sa.select(NurtureBlock).where(NurtureBlock.email == e, NurtureBlock.kind == "hold")
        )
    )
    for b in rows:
        s.delete(b)
    if rows:
        record_platform_event(
            s, actor="operator", action="nurture.hold_lifted", object_type="nurture_block",
            object_id=e, before={"holds": len(rows)}, after={"holds": 0}, at=now,
        )  # fmt: skip
    return len(rows)


def block(
    s: Session,
    email: str,
    kind: str,
    now: dt.datetime,
    *,
    until: dt.datetime | None = None,
    company_id: uuid.UUID | None = None,
) -> NurtureBlock:
    """Stop or hold one address (an operator's command); writes a platform event."""
    if kind not in ("stop", "hold"):
        raise ValueError(kind)
    row = NurtureBlock(
        email=email.strip().lower(), kind=kind, until=until, company_id=company_id, created_at=now
    )
    if kind == "hold":  # the latest hold counts (18 Dec 2026): it replaces any hold before it
        s.execute(
            sa.delete(NurtureBlock).where(
                NurtureBlock.email == row.email, NurtureBlock.kind == "hold"
            )
        )
    s.add(row)
    record_platform_event(
        s, actor="operator", action=f"nurture.{'held' if kind == 'hold' else 'person_stopped'}",
        object_type="nurture_block", object_id=row.email,
        after={"until": until.isoformat() if until else None}, at=now,
    )  # fmt: skip
    return row


def replace_dnc(s: Session, emails: list[str], now: dt.datetime) -> int:
    """The do-not-contact list becomes `emails` (lowercased, blanks and duplicates dropped)."""
    keep = sorted({e.strip().lower() for e in emails if e.strip() and "@" in e})
    before = s.scalar(
        sa.select(sa.func.count()).select_from(NurtureBlock).where(NurtureBlock.kind == "dnc")
    )
    s.execute(sa.delete(NurtureBlock).where(NurtureBlock.kind == "dnc"))
    for e in keep:
        s.add(NurtureBlock(email=e, kind="dnc", created_at=now))
    record_platform_event(
        s, actor="operator", action="nurture.dnc_replaced", object_type="nurture_block",
        object_id="dnc", before={"count": before}, after={"count": len(keep)}, at=now,
    )  # fmt: skip
    return len(keep)


# --- reading a trial's state ------------------------------------------------------------------


def _aware(t: dt.datetime | None) -> dt.datetime | None:
    if t is None:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


def sent(s: Session) -> tuple[frozenset[str], dt.datetime | None]:
    """The emails already sent to the company in scope, and when the last went."""
    rows = s.execute(sa.select(Event.action, Event.at).where(Event.action.like(ACTION + "%")))
    pairs = [(a[len(ACTION) :], _aware(at)) for a, at in rows]
    last = max((at for _, at in pairs if at is not None), default=None)
    return frozenset(k for k, _ in pairs), last


@dataclass(frozen=True)
class Person:
    email: str
    name: str | None


def signer_up(s: Session) -> Person | None:
    """The person who signed the company in scope up: its first owner."""
    from othor.core.models import AppUser, Membership

    row = s.execute(
        sa.select(AppUser.email, AppUser.name)
        .join(Membership, Membership.user_id == AppUser.id)
        .where(Membership.role == "owner")
        .order_by(Membership.created_at)
        .limit(1)
    ).first()
    return Person(str(row[0]), row[1]) if row else None


SAMPLE = "sample"  # company.origin of a visitor's copy of a sample company
SAMPLE_FIRST = "mail.nurture.sample_first"  # a platform event: S1 went to this person


def own_company(s: Session, email: str) -> bool:
    """The person has a company of their own (not a sample), open: their sample track stops.
    Run with no tenant scope."""
    from othor.core.models import AppUser, Membership

    return (
        s.scalar(
            sa.select(sa.func.count())
            .select_from(Membership)
            .join(AppUser, AppUser.id == Membership.user_id)
            .join(Company, Company.id == Membership.company_id)
            .where(
                AppUser.email == email.strip().lower(),
                sa.or_(Company.origin.is_(None), Company.origin != SAMPLE),
                Company.deleted_at.is_(None),
            )
        )
        or 0
    ) > 0


def _user_id(s: Session, email: str) -> uuid.UUID | None:
    from othor.core.models import AppUser

    return s.scalar(sa.select(AppUser.id).where(AppUser.email == email.strip().lower()))


def _sample_first(s: Session, email: str) -> bool:
    from othor.core.models import PlatformEvent

    uid = _user_id(s, email)
    if uid is None:
        return False
    return (
        s.scalar(
            sa.select(sa.func.count())
            .select_from(PlatformEvent)
            .where(PlatformEvent.action == SAMPLE_FIRST, PlatformEvent.object_id == str(uid))
        )
        or 0
    ) > 0


def night_tests(s: Session) -> int | None:
    """The statistical tests of the newest sealed night of the company in scope (the run's own
    count), or None before one."""
    from othor.engine.models import Run

    for summary in s.scalars(
        sa.select(Run.summary)
        .where(Run.status.in_(("done", "partial")))
        .order_by(Run.number.desc())
        .limit(5)
    ):
        got = ((summary or {}).get("sweep") or {}).get("tests")
        if got is not None:
            return int(got)
    return None


def gather(s: Session, c: Company, person: Person, now: dt.datetime, *, own: bool = False) -> State:
    """The trial's (or sample's) state, under its tenant scope, from its own metadata only.
    `own`: a sample's visitor has a company of their own (`own_company`, read unscoped)."""
    from othor.briefs.models import BriefIssue
    from othor.core.auth import last_seen

    keys, last = sent(s)
    if c.origin == SAMPLE:
        assert c.sample_ends_at is not None
        return State(
            now=now,
            signed_up=_aware(c.created_at) or now,
            trial_ends=_aware(c.sample_ends_at) or now,
            tz=c.timezone or "Asia/Kolkata",
            brief_time=c.brief_time or "06:00",
            sent=keys,
            last_sent=last,
            stopped=c.nurture_stopped_at is not None or blocked(s, person.email, now),
            founder_led=bool(c.founder_led),
            closed=c.deleted_at is not None and c.closed_by == SAMPLE,
            purge_after=_aware(c.purge_after),
            track=SAMPLE,
            own=own,
            tests=night_tests(s),
        )
    seen = last_seen(s, c.id)
    opened = s.scalar(sa.select(sa.func.max(Event.at)).where(Event.action == "brief.link_opened"))
    assert c.trial_ends_at is not None
    return State(
        now=now,
        signed_up=_aware(c.created_at) or now,
        trial_ends=_aware(c.trial_ends_at) or now,
        tz=c.timezone or "Asia/Kolkata",
        brief_time=c.brief_time or "06:00",
        sent=keys,
        last_sent=last,
        stopped=c.nurture_stopped_at is not None or blocked(s, person.email, now),
        founder_led=bool(c.founder_led),
        closed=c.deleted_at is not None and c.closed_by == "trial",
        purge_after=_aware(c.purge_after),
        last_sign_in=_aware(seen),
        last_open=_aware(opened),
        has_brief=(
            s.scalar(
                sa.select(sa.func.count())
                .select_from(BriefIssue)
                .where(BriefIssue.status == "ready")
            )
            or 0
        )
        > 0,
        sample_first=_sample_first(s, person.email),
    )


def facts(
    settings: Settings,
    key: InstanceKey,
    c: Company,
    person: Person,
    now: dt.datetime,
    s: Session | None = None,
) -> Facts:
    from othor.core import fmt
    from othor.core.localtime import local_date
    from othor.mail.nurture_emails import Facts

    def on(t: dt.datetime | None) -> str:
        return fmt.day_month_year(local_date(c, t)) if t else ""

    if c.origin == SAMPLE:
        from othor.core.numbers import N

        tests = night_tests(s) if s is not None else None  # the caller holds c's scope
        return Facts(
            company=c.name,
            name=person.name,
            stop_url=stop_url(settings, key, c.id, now),
            end_date=on(_aware(c.sample_ends_at)),
            url=settings.instance_url(c.slug, ""),
            tests=N.show(N.count(tests)) if tests is not None else "",
            bill=morning_bill() or "",
        )
    return Facts(
        company=c.name,
        name=person.name,
        stop_url=stop_url(settings, key, c.id, now),
        end_date=on(_aware(c.trial_ends_at)),
        purge_date=on(_aware(c.purge_after)),
    )


# the measured morning bill ("2¢"), for S5: given by the website plug-in from its measurement
# (the same figure as the site's "about 2¢ a day"); none on an install without it
BILL: list[Any] = []


def morning_bill() -> str | None:
    for fn in BILL:
        try:
            got = fn()
        except Exception:  # the email waits rather than say a wrong figure
            log.exception("the morning bill")
            continue
        if got:
            return str(got)
    return None


# --- sending ----------------------------------------------------------------------------------


def send(
    s: Session, settings: Settings, relay: Any, key: InstanceKey, c: Company, person: Person,
    email: str, now: dt.datetime,
) -> bool:  # fmt: skip
    """Send `email` to the person who signed up and log it. False when the relay is down (tried
    again on the next tick); a bounce is logged as sent, so it isn't tried again."""
    from othor.mail.nurture_emails import nurture_email
    from othor.mail.relay import Bounced, MailSendError

    msg = nurture_email(email, facts(settings, key, c, person, now, s), to=person.email,
                        settings=settings)  # fmt: skip
    bounced = False
    try:
        relay.send(msg)
    except Bounced:
        bounced = True
    except MailSendError:
        return False
    record_event(
        s, actor=ACTOR, action=ACTION + email, object_type="company", object_id=c.id,
        after={"bounced": bounced}, at=now,
    )  # fmt: skip
    if email == "S1" and (uid := _user_id(s, person.email)) is not None:
        # their own company's trial track skips its email 1 (the same "Quick question")
        record_platform_event(
            s, actor=ACTOR, action=SAMPLE_FIRST, object_type="user", object_id=uid,
            after={"company_id": str(c.id)}, at=now,
        )  # fmt: skip
    return True


def enabled(settings: Settings) -> bool:
    """Only where trials run (open sign-up with a trial), and once the sender and the cut-over
    are set (othor.ai)."""
    return (
        settings.signup == "open"
        and settings.trial_days > 0
        and bool(settings.nurture_from)
        and settings.nurture_since is not None
    )


def candidates(s: Session, settings: Settings) -> list[uuid.UUID]:
    """Trials (and samples) that entered: created at or after the cut-over, not purged, not
    stopped, not founder-led, open or closed by their trial's (sample's) end."""
    since = settings.nurture_since
    if since is None:
        return []
    return list(
        s.scalars(
            sa.select(Company.id)
            .where(
                sa.or_(
                    sa.and_(
                        Company.trial_ends_at.is_not(None),
                        sa.or_(Company.deleted_at.is_(None), Company.closed_by == "trial"),
                    ),
                    sa.and_(
                        Company.origin == SAMPLE,
                        Company.sample_ends_at.is_not(None),
                        sa.or_(Company.deleted_at.is_(None), Company.closed_by == SAMPLE),
                    ),
                ),
                Company.created_at >= since,
                Company.purged_at.is_(None),
                Company.nurture_stopped_at.is_(None),
                Company.founder_led.is_(False),
            )
            .order_by(Company.created_at)
        )
    )


def tick(
    sf: sessionmaker[Session], settings: Settings, relay: Any, key: InstanceKey, now: dt.datetime
) -> int:
    """Every minute in the worker, after `trials.tick`. Returns the emails sent."""
    from othor.core.tenancy import system_scope, tenant_scope

    if not enabled(settings):
        return 0
    with sf() as s, system_scope("nurture: trials that entered"):
        ids = candidates(s, settings)
    done = 0
    for cid in ids:
        try:
            with sf() as s, system_scope("nurture: one trial"):
                c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
                with tenant_scope(c.id):
                    person = signer_up(s)
                if person is None:
                    continue
                own = c.origin == SAMPLE and own_company(s, person.email)
                with tenant_scope(c.id):
                    email = pick(gather(s, c, person, now, own=own))
                    if email is None:
                        continue
                    if send(s, settings, relay, key, c, person, email, now):
                        s.commit()
                        done += 1
        except Exception:  # one trial's trouble never stops the others or the loop
            log.exception("trial email for company %s", cid)
    return done


@dataclass(frozen=True)
class Due:
    slug: str
    name: str | None
    email: str
    key: str
    at: dt.datetime


def due(
    sf: sessionmaker[Session], settings: Settings, now: dt.datetime, until: dt.date
) -> list[Due]:
    """`othor admin nurture --due`: each trial's next email and when it falls due, up to the end
    of `until` (UTC), if nothing about the trial changes meanwhile. Hour by hour."""
    from othor.core.tenancy import system_scope, tenant_scope

    end = dt.datetime.combine(until, dt.time(23, 59), tzinfo=dt.UTC)
    out: list[Due] = []
    with sf() as s, system_scope("nurture: what falls due"):
        for cid in candidates(s, settings):
            c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            with tenant_scope(c.id):
                person = signer_up(s)
            if person is None:
                continue
            own = c.origin == SAMPLE and own_company(s, person.email)
            with tenant_scope(c.id):
                st = gather(s, c, person, now, own=own)
            t = now
            while t <= end:
                k = pick(replace(st, now=t))
                if k is not None:
                    out.append(Due(c.slug, person.name, person.email, k, t))
                    break
                t = t.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    return out
