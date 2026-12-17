# SPDX-License-Identifier: Apache-2.0
"""Billing & plans, `/billing` (owner, 16 Dec 2026): its own page below Settings, where plans
apply (OTHOR_BILLING). The super admin sees and chooses; admins see it read-only; members and
installs without plans get a 404. The pickers redraw the page's part in place."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from othor import plans
from othor.core.models import AppUser, Membership
from othor.core.tenancy import tenant_scope
from othor.web import billing_view
from othor.web.context import services
from othor.web.routes.auth import not_found, page
from othor.web.routes.pages import Owner, shell_ctx, signed_in

router = APIRouter(include_in_schema=False)


@router.get("/billing", response_class=HTMLResponse)
def billing(
    request: Request,
    size: int | None = None,
    cycle: str | None = None,
    cur: str | None = None,
    pick: str | None = None,
    o: Owner = Depends(signed_in),
) -> Response:
    svc = services(request)
    if not plans.billing_on(svc.settings) or o.viewer.is_member:
        return not_found(request, o.site)
    from othor.ai import usage

    now = svc.clock()
    with svc.sf() as s, tenant_scope(o.company.id):
        people = int(s.scalar(sa.select(sa.func.count()).select_from(Membership)) or 0)
        owner = s.scalars(
            sa.select(AppUser.name)
            .join(Membership, Membership.user_id == AppUser.id)
            .where(Membership.role == "owner")
        ).first()
        used = usage.used_this_month(s, ZoneInfo(o.company.timezone), now)
    b = billing_view.view(
        o.company, svc.settings, o.viewer, owner, people, used, now,
        size=size, cycle=cycle, cur=cur, pick=pick,
        opened=any(v is not None for v in (size, cycle, cur, pick)),
    )  # fmt: skip
    return page(request, "pages/billing.html", {**shell_ctx(o, "billing"), "b": b})
