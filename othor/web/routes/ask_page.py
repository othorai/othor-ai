# SPDX-License-Identifier: Apache-2.0
"""The Ask Othor AI page (Chat 2.0, 0.43): `/ask` with the person's conversations, and soft
Delete with Undo. A question is asked through the one chat route (`/othor/reply`, subject
"ask"), which answers in the person's own conversation and lands back here with it open."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from othor.core import fmt
from othor.core.tenancy import tenant_scope
from othor.web.context import services
from othor.web.routes.auth import not_found, page
from othor.web.routes.pages import Owner, shell_ctx, signed_in
from othor.web.security import check_csrf

router = APIRouter()
CSRF = [Depends(check_csrf)]


@router.get("/ask", response_class=HTMLResponse)
def ask_page(request: Request, o: Owner = Depends(signed_in)) -> Response:
    from othor.web import ask_view

    svc = services(request)
    fmt.set_display_tz(o.company.timezone)
    now = svc.clock()
    with svc.sf() as s, tenant_scope(o.company.id):
        a = ask_view.page(
            s,
            request,
            user_id=o.viewer.id,
            company=o.company,
            today=fmt.local(now).date(),
            now=now,
        )
    return page(
        request,
        "pages/ask.html",
        {**shell_ctx(o, "ask"), "a": a, "ask_in_title": True},
    )


def _gone(request: Request, o: Owner) -> Response:
    return not_found(request, o.site)


@router.post("/ask/{cid}/delete", dependencies=CSRF)
def delete(request: Request, cid: str, o: Owner = Depends(signed_in)) -> Response:
    from othor.chat import history

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        t = history.own(s, o.viewer.id, cid)
        if t is None:
            return _gone(request, o)
        history.delete(s, t, now=svc.clock(), actor=str(o.viewer.id))
        s.commit()
        tid = t.id
    return RedirectResponse(f"/ask?deleted={tid}", 303)


@router.post("/ask/{cid}/restore", dependencies=CSRF)
def restore(request: Request, cid: str, o: Owner = Depends(signed_in)) -> Response:
    from othor.chat import history

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        t = history.own(s, o.viewer.id, cid, deleted=True)
        if t is None:
            return _gone(request, o)
        if t.deleted_at is not None:
            history.restore(s, t, actor=str(o.viewer.id))
            s.commit()
        tid = t.id
    return RedirectResponse(f"/ask?c={tid}", 303)
