# SPDX-License-Identifier: Apache-2.0
"""A member's suggestion to the admins (Members 2.0, 0.49).

A member's Tell Othor AI, answer or Business Model change drafts in their chat like anyone's; their
Apply sends it instead: one `member_change` proposal in the admins' To review, "from Rohit Mehra ·
Tell Othor AI", carrying the draft's changes as code wrote them. Nothing changes until an admin
accepts it (non-negotiable 6); accepting writes the same Business Model version the chat's Apply
would. A member whose suggestions are switched off (`can_suggest` False) sends nothing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.events import record_event
from othor.engine.models import Proposal

KIND = "member_change"


def may_suggest(scope: dict[str, Any] | None) -> bool:
    return bool((scope or {}).get("can_suggest", True))


def send(
    s: Session,
    draft: dict[str, Any],
    *,
    user_id: Any,
    name: str,
    message_id: Any = None,
) -> Proposal | None:
    """The member's draft as an open proposal (None: nothing to send, or already sent)."""
    changes = [dict(c) for c in draft.get("changes") or []]
    if not changes or not draft.get("ok", True):
        return None
    key = json.dumps([str(user_id), str(message_id or ""), changes], sort_keys=True, default=str)
    fp = "member:" + hashlib.sha256(key.encode()).hexdigest()[:56]
    if s.scalars(sa.select(Proposal.id).where(Proposal.fingerprint == fp)).first():
        return None
    title = str(draft.get("title") or "A change to the Business Model")
    p = Proposal(
        kind=KIND,
        text=title[:500],
        evidence={
            "line": str(draft.get("lead") or "")[:300],
            "changes": changes,
            "version": draft.get("version"),
            "confidence": "medium",
        },
        origin={"from_user": str(user_id), "from_name": name, "message": str(message_id or "")},
        fingerprint=fp,
    )
    s.add(p)
    s.flush()
    record_event(
        s,
        actor=str(user_id),
        action="member.proposal_sent",
        object_type="proposal",
        object_id=p.id,
        after={"kind": draft.get("kind"), "title": title, "changes": len(changes)},
    )
    return p


def from_line(p: Proposal) -> str:
    return f"from {(p.origin or {}).get('from_name') or 'a member'} · Tell Othor AI"


def changes(p: Proposal) -> list[Any]:
    """What accepting writes: the draft's own changes, as the chat's Apply would."""
    from othor.ontology import service

    return [
        service.put(str(c["type"]), str(c["key"]), dict(c.get("body") or {}))
        if c.get("op", "put") == "put"
        else service.retire(str(c["type"]), str(c["key"]))
        for c in (p.evidence or {}).get("changes") or []
    ]
