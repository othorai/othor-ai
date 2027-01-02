# SPDX-License-Identifier: Apache-2.0
"""Keep personal and AI working data only as long as the retention schedule says (issue #191,
owner 28 Nov 2026; docs/compliance/retention-schedule.md). Once a day, in the worker:

- **AI model calls:** after 90 days the call's input and output text are cleared. The row stays
  (prompt, model, tokens, timing, guard result) for AI usage and the audit log; a later call with
  the same inputs is a fresh call, never a reused answer. Numbers never come from these rows
  (non-negotiable 1), so no run, brief number or replay changes.
- **Sessions:** expired, or signed out more than 30 days ago, deleted.
- **Sign-in codes:** a day after they expire, deleted.
- **Invitations** (sign-up and member): 30 days after they were used, revoked or expired, deleted.
- **Contact requests:** after 12 months, deleted (as /privacy says).
- **Ask Othor AI conversations** a person deleted: 30 days after the delete, removed with their
  messages (0.43; kept conversations follow the company's data).

One `retention.cleaned` platform event a day carries the counts (counts only).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core.models import Base

MODEL_CALL_DAYS = 90
SESSION_GRACE = dt.timedelta(days=30)
CODE_GRACE = dt.timedelta(days=1)
INVITE_GRACE = dt.timedelta(days=30)
CONTACT_DAYS = 365
ACTION = "retention.cleaned"
HOUR_UTC = 21  # 02:30 IST, before the nightly runs' reads and after the day's last sign-ins


def _t(name: str, s: Session | None = None) -> sa.Table | None:
    """A table this install has: known to the code and present in the database (an Enterprise
    table is known when its plug-in is loaded, but exists only where its migrations ran)."""
    t = Base.metadata.tables.get(name)
    if t is None or s is None:
        return t
    return t if sa.inspect(s.get_bind()).has_table(name) else None


def _n(res: Any) -> int:
    return int(getattr(res, "rowcount", 0) or 0)


def clean(s: Session, now: dt.datetime) -> dict[str, int]:
    """One pass; returns the counts. Runs on the tables directly (system scope)."""
    done: dict[str, int] = {}
    mc = _t("model_call")
    if mc is not None:
        cut = now - dt.timedelta(days=MODEL_CALL_DAYS)
        # first, a call without text (unavailable, refused): its inputs, however old (#349: a
        # worker stopped for over a week, or rows from before this clean-up, were never reached
        # by a one-week window). Only inputs not yet cleared, so no row is rewritten every night.
        # Compared as text: Postgres has no `=` for json, and a cleared input is stored as "{}".
        done["model_call_inputs"] = _n(
            s.execute(
                sa.update(mc)
                .where(
                    mc.c.created_at < cut,
                    mc.c.output.is_(None),
                    sa.cast(mc.c.input, sa.Text) != "{}",
                )
                .values(input={})
            )
        )
        # a call with model text: clear it (the text is the only thing to keep for 90 days)
        done["model_call_text"] = _n(
            s.execute(
                sa.update(mc)
                .where(mc.c.created_at < cut, mc.c.output.is_not(None))
                .values(output=None, input={})
            )
        )
    a = _t("auth_session")
    if a is not None:
        done["sessions"] = _n(
            s.execute(
                sa.delete(a).where(
                    sa.or_(
                        a.c.expires_at < now,
                        sa.and_(a.c.revoked_at.is_not(None), a.c.revoked_at < now - SESSION_GRACE),
                    )
                )
            )
        )
    lc = _t("login_code")
    if lc is not None:
        done["sign_in_codes"] = _n(
            s.execute(sa.delete(lc).where(lc.c.expires_at < now - CODE_GRACE))
        )
    inv = _t("invitation")
    if inv is not None:
        old = now - INVITE_GRACE
        done["invitations"] = _n(
            s.execute(
                sa.delete(inv).where(
                    sa.or_(
                        inv.c.used_at < old,
                        inv.c.revoked_at < old,
                        sa.and_(inv.c.used_at.is_(None), inv.c.expires_at < old),
                    )
                )
            )
        )
    mi = _t("member_invitation", s)
    if mi is not None:
        old = now - INVITE_GRACE
        done["member_invitations"] = _n(
            s.execute(
                sa.delete(mi).where(
                    sa.or_(
                        mi.c.accepted_at < old,
                        mi.c.revoked_at < old,
                        sa.and_(mi.c.accepted_at.is_(None), mi.c.expires_at < old),
                    )
                )
            )
        )
    if _t("chat_thread") is not None:  # 0.43: Ask Othor AI conversations deleted 30 days ago
        from othor.chat import history

        done["conversations"] = history.purge(s, now)
    ar = _t("access_request")
    if ar is not None:
        done["contact_requests"] = _n(
            s.execute(sa.delete(ar).where(ar.c.created_at < now - dt.timedelta(days=CONTACT_DAYS)))
        )
    return done


def tick(sf: sessionmaker[Session], now: dt.datetime) -> dict[str, int] | None:
    """Every minute in the worker: once a day, from 21:00 UTC, one pass and its event."""
    from othor.core.events import record_platform_event
    from othor.core.models import PlatformEvent
    from othor.core.tenancy import system_scope

    if now.hour < HOUR_UTC:
        return None
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with sf() as s, system_scope("retention: the daily clean-up"):
        ran = s.scalar(
            sa.select(sa.func.count())
            .select_from(PlatformEvent)
            .where(PlatformEvent.action == ACTION, PlatformEvent.at >= day_start)
        )
        if ran:
            return None
        done = clean(s, now)
        record_platform_event(
            s,
            actor="system",
            action=ACTION,
            object_type="retention",
            object_id=now.date().isoformat(),
            after={"counts": done},
            at=now,
        )
        s.commit()
    return done
