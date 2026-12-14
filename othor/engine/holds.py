# SPDX-License-Identifier: Apache-2.0
"""The owner's snoozes and mutes (M6b, docs/04 §4). Each action writes its row and an event;
Undo ends the row (never deleted). The pages apply them at once through
`findings.overlay`; the run reads them as inputs (`orchestrator.active_holds`) from the next
night. Inside the company's tenant scope."""

from __future__ import annotations

import datetime as dt
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from othor.core.events import record_event
from othor.engine.findings import pattern_of
from othor.engine.models import Mute, Snooze, Watch

SNOOZE_DAYS = 7


def _label(f: dict[str, Any]) -> str:
    return str(f.get("title") or f.get("metric") or "")[:300]


def snooze(
    s: Any,
    f: dict[str, Any],
    *,
    actor: str,
    today: dt.date,
    origin: str | None = None,
    user_id: Any = None,
) -> Snooze:
    """`user_id` (Members 2.0): a member's own snooze, hiding the finding for them only; the
    night and everyone else never read it."""
    until = today + dt.timedelta(days=SNOOZE_DAYS)
    row = Snooze(
        fingerprint=f["fingerprint"], until=until, label=_label(f), actor=actor, user_id=user_id
    )
    s.add(row)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="finding.snoozed",
        object_type="finding",
        object_id=row.id,
        after={
            "fingerprint": f["fingerprint"],
            "until": until.isoformat(),
            **_from(origin),
            **_mine(user_id),
        },
    )
    return row


def mute(
    s: Any, f: dict[str, Any], *, actor: str, origin: str | None = None, user_id: Any = None
) -> Mute:
    row = Mute(
        pattern=pattern_of(f),
        fingerprint=f["fingerprint"],
        label=_label(f),
        actor=actor,
        user_id=user_id,
    )
    s.add(row)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="finding.muted",
        object_type="finding",
        object_id=row.id,
        after={
            "fingerprint": f["fingerprint"],
            "pattern": row.pattern,
            **_from(origin),
            **_mine(user_id),
        },
    )
    return row


def _mine(user_id: Any) -> dict[str, str]:
    """A member's own hold says so in its event (the Audit log reads "for themself")."""
    return {"for": str(user_id)} if user_id else {}


def _from(origin: str | None) -> dict[str, str]:
    """Where the hold was made (0.33): "sweep", "action-plan" (0.33: "what-to-do") or
    "brief-<uuid>"; Sweep's Suppressed tab says it ("from the action plan")."""
    return {"from": origin} if origin else {}


def origins(s: Any, ids: list[Any]) -> dict[str, str]:
    """Each hold row's origin from its event, where one was recorded (rows before 0.33: none)."""
    from othor.core.models import Event

    if not ids:
        return {}
    rows = s.execute(
        sa.select(Event.object_id, Event.after).where(
            Event.action.in_(("finding.snoozed", "finding.muted")),
            Event.object_id.in_([str(i) for i in ids]),
        )
    ).all()
    return {str(oid): str(a["from"]) for oid, a in rows if (a or {}).get("from")}


def undo(s: Any, fingerprint: str, *, actor: str, now: datetime, user_id: Any = None) -> int:
    """End this finding's snoozes and mutes. Returns how many were ended. `user_id`: a member's
    Undo ends their own holds only; None (an admin's) ends the company's."""
    rows: list[Any] = [
        *s.scalars(
            sa.select(Snooze).where(
                Snooze.fingerprint == fingerprint,
                Snooze.ended_at.is_(None),
                _whose(Snooze, user_id),
            )
        ),
        *s.scalars(
            sa.select(Mute).where(
                Mute.fingerprint == fingerprint, Mute.ended_at.is_(None), _whose(Mute, user_id)
            )
        ),
    ]
    for row in rows:
        row.ended_at = now
        record_event(
            s,
            actor=actor,
            action="finding.unsnoozed" if isinstance(row, Snooze) else "finding.unmuted",
            object_type="finding",
            object_id=row.id,
            before={"fingerprint": fingerprint},
            after={"ended": now.isoformat()},
        )
    return len(rows)


def _whose(model: Any, user_id: Any) -> Any:
    return model.user_id.is_(None) if user_id is None else model.user_id == user_id


def seen(model: Any) -> Any:
    """The company's holds, and in a member's request their own too (Members 2.0)."""
    from othor.core import viewing

    v = viewing.current()
    if v is None or v.user_id is None:
        return model.user_id.is_(None)
    return sa.or_(model.user_id.is_(None), model.user_id == v.user_id)


def active(s: Any, today: dt.date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(snoozes, mutes) active now, as plain data for `findings.overlay`: the company's, plus a
    member's own in their request. Read once per page while it reads (`othor.core.memo`)."""
    from othor.core import memo

    return memo.get(s, ("holds", today), lambda: _active(s, today))


def _active(s: Any, today: dt.date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sn = s.scalars(
        sa.select(Snooze).where(Snooze.ended_at.is_(None), Snooze.until >= today, seen(Snooze))
    ).all()
    mu = s.scalars(sa.select(Mute).where(Mute.ended_at.is_(None), seen(Mute))).all()
    return (
        [{"fingerprint": x.fingerprint, "until": x.until.isoformat()} for x in sn],
        [{"pattern": x.pattern, "fingerprint": x.fingerprint} for x in mu],
    )


def stop_watch(s: Any, watch_id: Any, *, actor: str, now: datetime) -> Watch | None:
    w: Watch | None = s.scalars(
        sa.select(Watch).where(Watch.id == watch_id, Watch.stopped_at.is_(None))
    ).first()
    if w is None:
        return None
    w.stopped_at = now
    record_event(
        s,
        actor=actor,
        action="watch.stopped",
        object_type="watch",
        object_id=w.id,
        before={"label": w.label, "status": w.status},
        after={"stopped": now.isoformat()},
    )
    return w
