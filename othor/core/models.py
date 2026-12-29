# SPDX-License-Identifier: Apache-2.0
"""Core metadata tables: company, app_user, membership, event (docs/03)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, relationship

from othor.core.naming import NAMING_CONVENTION


def utcnow() -> datetime:
    return datetime.now(UTC)


class UtcDateTime(sa.TypeDecorator[datetime]):
    """Timezone-aware UTC on every dialect (SQLite stores naive values; we re-attach UTC)."""

    impl = sa.DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: sa.Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime: use timezone-aware UTC")
        value = value.astimezone(UTC)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value: datetime | None, dialect: sa.Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, Any]: sa.JSON,
        datetime: UtcDateTime(),
    }


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)


class TenantMixin:
    """Every tenant table carries company_id and workspace_id (= company for now).

    Reads and writes are scoped by othor.core.tenancy; never query these tables unscoped.
    """

    @declared_attr
    @classmethod
    def company_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(sa.Uuid, sa.ForeignKey("company.id"), nullable=False, index=True)

    workspace_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AppendOnly:
    """Rows of these tables are never updated or deleted (ORM guard in othor.core.tenancy and a
    database trigger in their migration): event, spec."""

    __append_only__ = True


class Company(IdMixin, Base):
    """The tenant root: its id is the company_id of every tenant row."""

    __tablename__ = "company"

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    slug: Mapped[str] = mapped_column(sa.String(63), unique=True)
    name: Mapped[str] = mapped_column(sa.String(200))
    website: Mapped[str | None] = mapped_column(sa.String(300))
    fiscal_year_start_month: Mapped[int] = mapped_column(sa.SmallInteger, default=4)
    currency: Mapped[str] = mapped_column(sa.String(3), default="INR")
    number_format: Mapped[str] = mapped_column(sa.String(16), default="indian")
    timezone: Mapped[str] = mapped_column(sa.String(64), default="Asia/Kolkata")
    run_time: Mapped[str] = mapped_column(sa.String(5), default="02:00")
    brief_time: Mapped[str] = mapped_column(sa.String(5), default="06:00")
    paused: Mapped[bool] = mapped_column(default=False)
    email_delivery: Mapped[bool] = mapped_column(default=True)
    # 8e, the weekly digest (M9): retired in 0.30; the column stays, unread
    weekly_digest: Mapped[bool] = mapped_column(default=False)
    # Big Picture's language (v0.19, M19.5): en · hi (a try)
    report_language: Mapped[str] = mapped_column(sa.String(8), default="en")
    # Settings › Charts (v0.25 M25.1): smooth lines; values on lines ("key" points or "off")
    chart_smooth: Mapped[bool] = mapped_column(default=True)
    chart_values: Mapped[str] = mapped_column(sa.String(8), default="key")
    # the company's logo (M15.7): a PNG we re-encoded, stored as companies/<id>/logo/<sha>.png
    logo_sha: Mapped[str | None] = mapped_column(sa.String(64))
    # the browser tab's icon (Company identity 1.0, 0.37): None = the logo when there is one,
    # else the letters of the name; "letters" = the letters even with a logo (the owner chose)
    tab_icon: Mapped[str | None] = mapped_column(sa.String(8))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column()
    # closed by the owner (M18.2): purged after this, unless support reopens it before
    purge_after: Mapped[datetime | None] = mapped_column()
    closed_by: Mapped[str | None] = mapped_column(sa.String(64))
    # open sign-up (owner, 16 Nov 2026): a company's own monthly AI token cap (None = the
    # install's OTHOR_AI_MONTHLY_TOKENS), and the 14-day trial of a company that signed up itself
    ai_cap_tokens: Mapped[int | None] = mapped_column()
    trial_ends_at: Mapped[datetime | None] = mapped_column()
    trial_reminded_at: Mapped[datetime | None] = mapped_column()
    # 0.57, the founder's trial emails (othor.nurture): stopped from the footer's link; the
    # trial is founder-led (a call already), so none go
    nurture_stopped_at: Mapped[datetime | None] = mapped_column()
    founder_led: Mapped[bool] = mapped_column(default=False)
    purged_at: Mapped[datetime | None] = mapped_column()  # M18.3: scrubbed to a placeholder
    # 13 Dec 2026: "sample" for a visitor's copy of a sample company (a website plug-in makes
    # it; the founder's emails give it the sample track), closed at `sample_ends_at`; None for a
    # company set up by its owner
    origin: Mapped[str | None] = mapped_column(sa.String(16))
    sample_ends_at: Mapped[datetime | None] = mapped_column()
    # plans (othor.plans, 16 Dec 2026; read only where OTHOR_BILLING is on): free · growth · scale ·
    # enterprise, the group of numbers bought, monthly · yearly, a trial's or a grant's end, and
    # the billing provider's ids (release 3)
    plan: Mapped[str | None] = mapped_column(sa.String(16))
    plan_numbers: Mapped[int | None] = mapped_column()
    plan_cycle: Mapped[str | None] = mapped_column(sa.String(8))
    plan_until: Mapped[datetime | None] = mapped_column()
    billing_customer_id: Mapped[str | None] = mapped_column(sa.String(64))
    billing_subscription_id: Mapped[str | None] = mapped_column(sa.String(64))
    # Stripe (0.60, othor.billing): the currency the plan is paid in (inr · usd; fixed once
    # bought), when it renews, the card on file as Stripe reports it (brand and last four digits
    # only; never a card number), and when the last payment failed (the banner; Free 7 days on)
    plan_currency: Mapped[str | None] = mapped_column(sa.String(3))
    billing_renews_at: Mapped[datetime | None] = mapped_column()
    billing_card_brand: Mapped[str | None] = mapped_column(sa.String(16))
    billing_card_last4: Mapped[str | None] = mapped_column(sa.String(4))
    billing_failed_at: Mapped[datetime | None] = mapped_column()
    # per-user billing (owner, 23 Dec 2026): the users the Stripe subscription is for (its
    # quantity, as Stripe last reported it); People is the only place users are managed
    billing_seats: Mapped[int | None] = mapped_column()
    # 0.61: everyone signs in with two steps (Settings > Security, the super admin or an admin)
    require_two_step: Mapped[bool] = mapped_column(default=False)

    memberships: Mapped[list[Membership]] = relationship(back_populates="company")


class AppUser(IdMixin, Base):
    """Global identity (an email). `user` is reserved in Postgres, hence app_user."""

    __tablename__ = "app_user"

    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    name: Mapped[str | None] = mapped_column(sa.String(200))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # Two-step sign-in (0.61, othor.core.two_step): the authenticator key, encrypted under the
    # instance key (subkey "totp"), never logged; on since when (NULL: set-up not finished, or
    # off); the last 30-second step used (a code works once); wrong codes and the lock, as the
    # email code's (5 tries, 15 minutes)
    totp_secret_enc: Mapped[str | None] = mapped_column(sa.Text)
    totp_on_at: Mapped[datetime | None] = mapped_column()
    totp_last_step: Mapped[int | None] = mapped_column(sa.BigInteger)
    two_step_attempts: Mapped[int] = mapped_column(default=0)
    two_step_locked_until: Mapped[datetime | None] = mapped_column()

    @sa.orm.validates("email")
    def _lower(self, _key: str, value: str) -> str:
        return value.strip().lower()


class Membership(IdMixin, TenantMixin, Base):
    __tablename__ = "membership"
    __table_args__ = (sa.UniqueConstraint("company_id", "user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id"))
    role: Mapped[str] = mapped_column(sa.String(32), default="owner")
    # Members 2.0 (0.49): a member's part of the business (othor.briefs.scope's shape, plus
    # `only` and the switches); None for the super admin ("owner") and admins (everything). A
    # member with none stored sees nothing (fail closed). `title`: what they look after, in the
    # admin's words ("Sales head, North").
    scope: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    title: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)

    company: Mapped[Company] = relationship(back_populates="memberships")


class Event(AppendOnly, IdMixin, TenantMixin, Base):
    """Append-only log of every owner action and system event. Never updated or deleted."""

    __tablename__ = "event"
    __table_args__ = (
        sa.Index("ix_event_company_at", "company_id", "at"),
        sa.Index("ix_event_company_object", "company_id", "object_type", "object_id"),
    )

    actor: Mapped[str] = mapped_column(sa.String(64))  # user id or 'system'
    action: Mapped[str] = mapped_column(sa.String(100))
    object_type: Mapped[str] = mapped_column(sa.String(64))
    object_id: Mapped[str] = mapped_column(sa.String(100))
    before: Mapped[dict[str, Any] | None] = mapped_column()
    after: Mapped[dict[str, Any] | None] = mapped_column()
    at: Mapped[datetime] = mapped_column(default=utcnow)


class BillingEvent(IdMixin, TenantMixin, Base):
    """0.60: each Stripe webhook event for a company, stored once by its id, so a delivery
    Stripe repeats is applied once (othor.billing.events). An event naming no company we know
    is answered and not stored."""

    __tablename__ = "billing_event"
    __table_args__ = (sa.UniqueConstraint("stripe_id"),)

    stripe_id: Mapped[str] = mapped_column(sa.String(255))
    kind: Mapped[str] = mapped_column(sa.String(64))
    object_id: Mapped[str | None] = mapped_column(sa.String(255))  # the session, invoice, …


class BillingInvoice(IdMixin, TenantMixin, Base):
    """0.60: a paid Stripe invoice, as Billing & plans lists it: what for, the amounts in the
    currency's smallest unit (paise, cents) as Stripe sent them, and Stripe's PDF link."""

    __tablename__ = "billing_invoice"
    __table_args__ = (sa.UniqueConstraint("stripe_id"),)

    stripe_id: Mapped[str] = mapped_column(sa.String(255))
    issued_at: Mapped[datetime] = mapped_column()
    plan: Mapped[str | None] = mapped_column(sa.String(16))
    plan_numbers: Mapped[int | None] = mapped_column()
    plan_cycle: Mapped[str | None] = mapped_column(sa.String(8))
    currency: Mapped[str] = mapped_column(sa.String(3))
    amount: Mapped[int] = mapped_column(sa.BigInteger)  # before tax
    tax: Mapped[int] = mapped_column(sa.BigInteger)
    total: Mapped[int] = mapped_column(sa.BigInteger)
    pdf_url: Mapped[str | None] = mapped_column(sa.String(1000))


class RecoveryCode(IdMixin, Base):
    """Two-step sign-in (0.61): one of a person's ten recovery codes, as an HMAC (never in
    clear), each used once. Global, as app_user: only othor.core.two_step touches it."""

    __tablename__ = "recovery_code"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str] = mapped_column(sa.String(64))
    used_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LoginCode(IdMixin, Base):
    """A 6-digit email code (sign-in or signup). Stored as an HMAC, never in clear.

    Not a TenantMixin table: it's read before a company scope exists (signup has none).
    Only othor.core.auth touches it.
    """

    __tablename__ = "login_code"
    __table_args__ = (sa.Index("ix_login_code_lookup", "email", "purpose", "company_id"),)

    company_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("company.id"))
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    email: Mapped[str] = mapped_column(sa.String(320))
    purpose: Mapped[str] = mapped_column(sa.String(16))  # signin | signup | close
    code_hash: Mapped[str] = mapped_column(sa.String(64))
    payload: Mapped[dict[str, Any] | None] = mapped_column()
    # who asked for it (0.61.13): HMACs of the browser's token and its network, and whether this
    # person has signed in from that browser before. A code works only in the browser that asked
    browser: Mapped[str | None] = mapped_column(sa.String(64))
    network: Mapped[str | None] = mapped_column(sa.String(64))
    known: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[datetime] = mapped_column()
    attempts: Mapped[int] = mapped_column(default=0)
    resend_after: Mapped[datetime] = mapped_column()
    locked_until: Mapped[datetime | None] = mapped_column()
    used_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuthSession(IdMixin, Base):
    """A signed-in browser session (cookie token stored as SHA-256). Also carries the one-use
    signup handoff from the root host to the company host.

    Not a TenantMixin table: it's how a request finds its company. Only othor.core.auth uses it.
    """

    __tablename__ = "auth_session"

    company_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("company.id"), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("app_user.id"), index=True)
    token_hash: Mapped[str | None] = mapped_column(sa.String(64), unique=True)
    handoff_hash: Mapped[str | None] = mapped_column(sa.String(64), unique=True)
    handoff_expires_at: Mapped[datetime | None] = mapped_column()
    expires_at: Mapped[datetime] = mapped_column()
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    user_agent: Mapped[str | None] = mapped_column(sa.String(300))


class Invitation(IdMixin, Base):
    """A pre-approved sign-up link (M11d part C): `othor.ai/signup?invite=<code>`. The code is
    128 random bits; only its SHA-256 is stored. Single use, bound to one email, expires.

    Not a TenantMixin table: it exists before its company. Only othor.core.auth touches it.
    """

    __tablename__ = "invitation"

    code_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    email: Mapped[str] = mapped_column(sa.String(320))
    company_name: Mapped[str | None] = mapped_column(sa.String(200))
    expires_at: Mapped[datetime] = mapped_column()
    used_at: Mapped[datetime | None] = mapped_column()
    used_by_company: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("company.id"))
    # 13 Dec 2026: the company it sets up gets the trial emails only when made with --nurture;
    # otherwise it is founder-led (a manually onboarded customer)
    nurture: Mapped[bool] = mapped_column(default=False, server_default=sa.false())
    revoked_at: Mapped[datetime | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccessRequest(IdMixin, Base):
    """A Contact us message (Request access in M11d part C; one form with a topic from 17 Nov
    2026): kept 12 months, deleted on request. One per email, topic and day (a double submit is
    the same message). Only othor.core.auth touches it."""

    __tablename__ = "access_request"
    __table_args__ = (sa.UniqueConstraint("email", "day", "topic"),)

    name: Mapped[str] = mapped_column(sa.String(200))
    email: Mapped[str] = mapped_column(sa.String(320))
    company: Mapped[str] = mapped_column(sa.String(200))
    team_size: Mapped[str | None] = mapped_column(
        sa.String(32)
    )  # a range (site_content.TEAM_SIZES)
    runs_today: Mapped[str | None] = mapped_column(sa.Text)  # the systems they run, in their words
    message: Mapped[str | None] = mapped_column(sa.Text)  # "Anything else"
    topic: Mapped[str | None] = mapped_column(sa.String(32))  # othor.core.contact; None before
    company_slug: Mapped[str | None] = mapped_column(sa.String(63))  # sent from the app
    day: Mapped[str] = mapped_column(sa.String(10))  # UTC date, for the once-a-day rule
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PlatformEvent(AppendOnly, IdMixin, Base):
    """Append-only log of instance-level events that belong to no company yet (M11d part C):
    invitations created, used, revoked or refused as expired, and requests for access. Same
    shape as `event`, without the company."""

    __tablename__ = "platform_event"
    __table_args__ = (sa.Index("ix_platform_event_at", "at"),)

    actor: Mapped[str] = mapped_column(sa.String(64))  # 'operator', 'system' or a user id
    action: Mapped[str] = mapped_column(sa.String(100))
    object_type: Mapped[str] = mapped_column(sa.String(64))
    object_id: Mapped[str] = mapped_column(sa.String(100))
    before: Mapped[dict[str, Any] | None] = mapped_column()
    after: Mapped[dict[str, Any] | None] = mapped_column()
    at: Mapped[datetime] = mapped_column(default=utcnow)


class NurtureBlock(IdMixin, Base):
    """0.57: a person the founder's trial emails skip (othor.nurture), from `othor admin
    nurture`: `stop` (for good), `hold` (until a date: GTM or the founder is talking to them) or
    `dnc` (the do-not-contact list, replaced whole by `--dnc <file>`). By email address, lowercased.
    Instance-level like `platform_event` (no workspace); `company_id` names the trial when known,
    so the company's purge removes the address with it."""

    __tablename__ = "nurture_block"
    __table_args__ = (sa.Index("ix_nurture_block_email", "email"),)

    email: Mapped[str] = mapped_column(sa.String(320))
    kind: Mapped[str] = mapped_column(sa.String(8))  # stop · hold · dnc
    until: Mapped[datetime | None] = mapped_column()
    company_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("company.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PurgeLock(Base):
    """M18.3: while a row exists for a company, the append-only triggers on `event` and `spec`
    let its rows be deleted (never updated). It exists only inside the purge's transaction."""

    __tablename__ = "purge_lock"

    company_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("company.id"), primary_key=True)
    started_at: Mapped[datetime] = mapped_column()


class SetupState(IdMixin, TenantMixin, Base):
    """Where the owner is in onboarding; signing in again resumes here (docs/01 §3)."""

    __tablename__ = "setup_state"
    __table_args__ = (sa.UniqueConstraint("company_id"),)

    current_step: Mapped[str] = mapped_column(sa.String(32), default="company")
    step_data: Mapped[dict[str, Any] | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class SummaryLayout(IdMixin, TenantMixin, Base):
    """The owner's Summary page (v0.16, M16.2): area order, hidden areas, the lead number they
    picked per area, and the view they last chose (window, comparison, % or absolute, split).
    The page is retired (owner, 3 Dec 2026); the table stays, unused, rather than dropped."""

    __tablename__ = "summary_layout"
    __table_args__ = (sa.UniqueConstraint("company_id"),)

    order: Mapped[list[str] | None] = mapped_column(sa.JSON)
    hidden: Mapped[list[str] | None] = mapped_column(sa.JSON)
    leads: Mapped[dict[str, Any] | None] = mapped_column()
    view: Mapped[dict[str, Any] | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
