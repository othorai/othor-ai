# SPDX-License-Identifier: Apache-2.0
"""A member reads only the issues made for their part (0.61.10).

An issue keeps the words, figures and charts of the brief version that made it. Whether a member may
open a brief is decided on its scope today (`othor.briefs.service.in_view`), so a brief narrowed to
their part would still hold the wider issues made before. While a member's view is set
(`othor.core.viewing`), every read of `BriefIssue`, on any page, partial, PDF or chat tool, keeps
only the issues whose own version's scope fits inside theirs. An issue whose version isn't stored
is left out. Admins, signed links, the night and replay have no view: nothing changes for them."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, with_loader_criteria

from othor.core import viewing

_KEY = "othor_member_issues"


def criteria(s: Session) -> Any | None:
    """The loader option for this session's member, worked out once; None with no member view."""
    from othor import figures
    from othor.briefs.models import BriefIssue, BriefVersion
    from othor.briefs.scope import fits_inside

    view = viewing.current()
    if view is None:
        return None
    got = s.info.get(_KEY)
    if got is not None and got[0] is view:
        return got[1]
    s.info[_KEY] = (view, None)  # the read of the versions below passes through here too
    try:
        spec = figures.latest_spec(s)
        ok: dict[Any, list[int]] = {}
        for bid, number, body in s.execute(
            sa.select(BriefVersion.brief_id, BriefVersion.number, BriefVersion.body)
        ):
            if fits_inside(dict((body or {}).get("scope") or {}), view.scope, spec):
                ok.setdefault(bid, []).append(number)
        mine = sa.or_(
            sa.false(),
            *(
                sa.and_(BriefIssue.brief_id == b, BriefIssue.brief_version.in_(ns))
                for b, ns in ok.items()
            ),
        )
        opt = with_loader_criteria(BriefIssue, mine, include_aliases=True)
    except BaseException:
        s.info.pop(_KEY, None)
        raise
    s.info[_KEY] = (view, opt)
    return opt
