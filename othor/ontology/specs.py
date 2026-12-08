# SPDX-License-Identifier: Apache-2.0
"""A run's compiled spec, read once per read-only page (Home speed, 8 Dec 2026).

A spec is a few hundred KB of JSON and Home read the same one six or seven times (the page, the
checks strip, the briefs' words, the forecasts, the to-do list's units). Inside `memo.reading`
the row is read once and shared; outside it, every call reads the database, as before. The row
is the session's own object either way (its identity map already shared it between callers)."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import NoResultFound

from othor.core import memo
from othor.ontology.models import Spec


def by_id(s: Any, spec_id: Any) -> Spec | None:
    """The spec row with this id, or None."""
    row: Spec | None = memo.get(
        s,
        ("spec_row", spec_id),
        lambda: s.scalars(sa.select(Spec).where(Spec.id == spec_id)).first(),
    )
    return row


def one(s: Any, spec_id: Any) -> Spec:
    """`by_id`, raising as `.one()` does when there's none."""
    row = by_id(s, spec_id)
    if row is None:
        raise NoResultFound("No row was found when one was required")
    return row
