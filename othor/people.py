# SPDX-License-Identifier: Apache-2.0
"""One person's data, on request (GDPR Art. 15/17/20, DPDP Act s.11–12; issue #186, 28 Nov 2026).

`held(s, email)` lists everything Othor AI holds about one person, across companies: the account,
memberships, sessions (times and browser only, never a token), sign-in codes (counts only),
Ask Othor AI conversations (counts per company; 0.43),
invitations, brief recipient rows and their email deliveries (counts by status), contact-form
requests, and how many audit events name them as the actor. No customer source rows: Othor AI
leaves personal columns out and stores none of them.

`erase(s, email, …)` removes or anonymises it: memberships, sessions, codes, invitations, contact
requests and the person's Ask Othor AI conversations are deleted; a brief recipient row is
anonymised (its deliveries keep their counts, with no address); the account goes. Audit events
are append-only and keep the person's
id (and, for membership events, the email they recorded) under the audit log's own retention:
that is the record of who did what. Refused while the person is a company's super admin: the
company is closed first, or its ownership moves.

`forget_if_last(s, user_id)` is the member-removal rule (the same as the company purge): when the
removed membership was the person's last, their sessions, codes and account go.

Everything runs on the tables directly (as `othor.purging` does), so it works inside a company
scope (a removal) or the system scope (an operator request).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.models import Base


class PersonError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def _t(name: str, s: Session | None = None) -> sa.Table | None:
    """A table this install has: known to the code and present in the database (an Enterprise
    table is known when its plug-in is loaded, but exists only where its migrations ran)."""
    t = Base.metadata.tables.get(name)
    if t is None or s is None:
        return t
    return t if sa.inspect(s.get_bind()).has_table(name) else None


def _tab(name: str) -> sa.Table:
    t = _t(name)
    assert t is not None, name
    return t


def norm(email: str) -> str:
    return (email or "").strip().lower()


def ref(email: str) -> str:
    """How the platform event names a person it erased: a hash, never the address."""
    return hashlib.sha256(norm(email).encode()).hexdigest()[:16]


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, dt.datetime | dt.date) else v


def _slugs(s: Session, ids: set[Any]) -> dict[Any, str]:
    if not ids:
        return {}
    c = _tab("company")
    return {i: sl for i, sl in s.execute(sa.select(c.c.id, c.c.slug).where(c.c.id.in_(ids)))}


def _user(s: Session, email: str) -> Any:
    u = _tab("app_user")
    return s.execute(sa.select(u).where(sa.func.lower(u.c.email) == norm(email))).first()


def held(s: Session, email: str) -> dict[str, Any]:
    e = norm(email)
    out: dict[str, Any] = {"email": e, "account": None}
    user = _user(s, e)
    uid = user.id if user is not None else None
    if user is not None:
        out["account"] = {
            "id": str(user.id),
            "name": user.name,
            "created_at": _iso(getattr(user, "created_at", None)),
        }
        m = _tab("membership")
        rows = s.execute(sa.select(m.c.company_id, m.c.role).where(m.c.user_id == uid)).all()
        slug = _slugs(s, {r.company_id for r in rows})
        out["memberships"] = [{"company": slug.get(r.company_id), "role": r.role} for r in rows]
        a = _tab("auth_session")
        srows = s.execute(sa.select(a).where(a.c.user_id == uid)).all()
        sslug = _slugs(s, {r.company_id for r in srows})
        out["sessions"] = [
            {
                "company": sslug.get(r.company_id),
                "created_at": _iso(r.created_at),
                "last_seen_at": _iso(r.last_seen_at),
                "expires_at": _iso(r.expires_at),
                "revoked_at": _iso(r.revoked_at),
                "browser": r.user_agent,
            }
            for r in srows
        ]
        ct = _tab("chat_thread")  # 0.43: Ask Othor AI's conversations, counts per company
        crows = s.execute(
            sa.select(ct.c.company_id, sa.func.count())
            .where(ct.c.user_id == uid)
            .group_by(ct.c.company_id)
        ).all()
        cslug = _slugs(s, {r[0] for r in crows})
        out["conversations"] = [{"company": cslug.get(r[0]), "count": int(r[1])} for r in crows]
        ev = _tab("event")
        out["audit_events_as_actor"] = int(
            s.scalar(sa.select(sa.func.count()).select_from(ev).where(ev.c.actor == str(uid))) or 0
        )
    lc = _tab("login_code")
    out["sign_in_codes"] = int(
        s.scalar(sa.select(sa.func.count()).select_from(lc).where(lc.c.email == e)) or 0
    )
    inv = _tab("invitation")
    out["invitations"] = [
        {
            "company_name": r.company_name,
            "created_at": _iso(r.created_at),
            "expires_at": _iso(r.expires_at),
            "used_at": _iso(r.used_at),
            "revoked_at": _iso(r.revoked_at),
        }
        for r in s.execute(sa.select(inv).where(inv.c.email == e))
    ]
    mi = _t("member_invitation", s)
    if mi is not None:
        rows = s.execute(sa.select(mi).where(mi.c.email == e)).all()
        slug = _slugs(s, {r.company_id for r in rows})
        out["member_invitations"] = [
            {
                "company": slug.get(r.company_id),
                "role": r.role,
                "expires_at": _iso(r.expires_at),
                "accepted_at": _iso(r.accepted_at),
                "revoked_at": _iso(r.revoked_at),
            }
            for r in rows
        ]
    rc, br, dl = _tab("recipient"), _tab("brief"), _tab("delivery")
    rows = s.execute(
        sa.select(rc, br.c.name.label("brief_name"))
        .join(br, br.c.id == rc.c.brief_id)
        .where(sa.func.lower(rc.c.email) == e)
    ).all()
    slug = _slugs(s, {r.company_id for r in rows})
    recips = []
    for r in rows:
        by_status = {
            st: int(n)
            for st, n in s.execute(
                sa.select(dl.c.status, sa.func.count())
                .where(dl.c.recipient_id == r.id)
                .group_by(dl.c.status)
            )
        }
        recips.append(
            {
                "company": slug.get(r.company_id),
                "brief": r.brief_name,
                "name": r.name,
                "role": r.role,
                "status": r.status,
                "added_by": r.added_by,
                "emails": by_status,
            }
        )
    out["brief_recipient"] = recips
    ar = _tab("access_request")
    out["contact_requests"] = [
        {
            "name": r.name,
            "company": r.company,
            "topic": r.topic,
            "day": r.day,
            "team_size": r.team_size,
            "systems": r.runs_today,
            "message": r.message,
        }
        for r in s.execute(sa.select(ar).where(sa.func.lower(ar.c.email) == e))
    ]
    if (rw := _t("site_reward_claim", s)) is not None:  # othor.ai's contributor rewards
        out["reward_details"] = [
            {k: _iso(v) if k.endswith("_at") else v for k, v in r._mapping.items() if k != "id"}
            for r in s.execute(sa.select(rw).where(rw.c.email == e))
        ]
    return out


def _sessions_and_codes(s: Session, uid: Any, email: str) -> int:
    a, lc, rc = _tab("auth_session"), _tab("login_code"), _tab("recovery_code")
    n = s.execute(sa.delete(a).where(a.c.user_id == uid)).rowcount  # type: ignore[attr-defined]
    n += s.execute(sa.delete(rc).where(rc.c.user_id == uid)).rowcount  # type: ignore[attr-defined]
    n += s.execute(sa.delete(lc).where(lc.c.email == norm(email))).rowcount  # type: ignore[attr-defined]
    return int(n)


def forget_if_last(s: Session, user_id: uuid.UUID) -> bool:
    """After a membership is removed: when it was the person's last, their sessions, sign-in
    codes and account go (the company purge's rule, othor.purging). Returns whether it did."""
    m, u = _tab("membership"), _tab("app_user")
    left = s.scalar(sa.select(sa.func.count()).select_from(m).where(m.c.user_id == user_id))
    if left:
        return False
    row = s.execute(sa.select(u.c.email).where(u.c.id == user_id)).first()
    if row is None:
        return False
    _sessions_and_codes(s, user_id, row.email)
    s.execute(sa.delete(u).where(u.c.id == user_id))
    return True


def erase(s: Session, email: str, *, now: dt.datetime, actor: str = "operator") -> dict[str, int]:
    """Erase one person (see the module). Returns counts per kind; records `person.erased` with
    the counts and a hash of the address (never the address)."""
    from othor.core.events import record_platform_event

    e = norm(email)
    user = _user(s, e)
    done: dict[str, int] = {}
    if user is not None:
        m = _tab("membership")
        owns = s.execute(
            sa.select(m.c.company_id).where(m.c.user_id == user.id, m.c.role == "owner")
        ).all()
        if owns:
            names = ", ".join(sorted(v for v in _slugs(s, {r[0] for r in owns}).values()))
            raise PersonError("super_admin", names)
        done["memberships"] = int(
            s.execute(sa.delete(m).where(m.c.user_id == user.id)).rowcount  # type: ignore[attr-defined]
        )
        done["sessions_and_codes"] = _sessions_and_codes(s, user.id, e)
        from othor.chat import history

        done["conversations"] = history.forget_person(s, user.id)  # 0.43: Ask Othor AI's
    else:
        lc = _tab("login_code")
        done["sessions_and_codes"] = int(
            s.execute(sa.delete(lc).where(lc.c.email == e)).rowcount  # type: ignore[attr-defined]
        )
    inv = _tab("invitation")
    done["invitations"] = int(s.execute(sa.delete(inv).where(inv.c.email == e)).rowcount)  # type: ignore[attr-defined]
    mi = _t("member_invitation", s)
    if mi is not None:
        done["member_invitations"] = int(
            s.execute(sa.delete(mi).where(mi.c.email == e)).rowcount  # type: ignore[attr-defined]
        )
    rc, lt = _tab("recipient"), _tab("link_token")
    rids = [r[0] for r in s.execute(sa.select(rc.c.id).where(sa.func.lower(rc.c.email) == e))]
    for rid in rids:
        s.execute(
            sa.update(rc)
            .where(rc.c.id == rid)
            .values(
                email=f"erased-{rid.hex[:12]}@erased.invalid",
                name="",
                role="",
                status="removed",
                added_by="",
            )
        )
    if rids:
        s.execute(
            sa.update(lt)
            .where(lt.c.recipient_id.in_(rids), lt.c.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    done["brief_recipients"] = len(rids)
    ar = _tab("access_request")
    done["contact_requests"] = int(
        s.execute(sa.delete(ar).where(sa.func.lower(ar.c.email) == e)).rowcount  # type: ignore[attr-defined]
    )
    if (rw := _t("site_reward_claim", s)) is not None:
        done["reward_details"] = int(
            s.execute(sa.delete(rw).where(rw.c.email == e)).rowcount  # type: ignore[attr-defined]
        )
    if user is not None:
        u = _tab("app_user")
        done["account"] = int(s.execute(sa.delete(u).where(u.c.id == user.id)).rowcount)  # type: ignore[attr-defined]
    record_platform_event(
        s,
        actor=actor,
        action="person.erased",
        object_type="person",
        object_id=ref(e),
        after={"counts": done},
        at=now,
    )
    return done
