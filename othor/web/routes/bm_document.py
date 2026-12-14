# SPDX-License-Identifier: Apache-2.0
"""The Business Model as a document, out and back in (0.42, docs/plans/bm-document.md).

Downloads (PDF, Word, Markdown) and Update from a document: upload, Apply, Discard, Undo. The
super admin and admins only (owner, 27 Nov 2026); every route reads the signed-in company's own
rows (tenant scope), so another company's import is a 404. Each action is one event row; nothing
of the document's content is logged.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from othor.core.localtime import local_date
from othor.core.tenancy import tenant_scope
from othor.ontology import service
from othor.ontology.compiler import compile_version
from othor.web.context import services
from othor.web.errors import render_limit
from othor.web.routes.auth import not_found
from othor.web.routes.pages import Bounce, Owner, signed_in
from othor.web.security import check_csrf

router = APIRouter(include_in_schema=False)
CSRF = [Depends(check_csrf)]
ADMINS_ONLY = "Only the super admin or an admin can download or update the Business Model."
GONE = ("There’s no such list", ("Business Model", "/ontology"))


def admins(request: Request) -> Owner:
    """signed_in, for the super admin and admins (owner's answer 2, 27 Nov 2026)."""
    o = signed_in(request)
    if o.viewer.is_admin:
        return o
    from othor.web.errors import toast

    raise Bounce(toast(request, ADMINS_ONLY, 403))


def _today(request: Request, o: Owner) -> dt.date:
    return local_date(o.company, services(request).clock())


def _gateway(request: Request) -> Any:
    from othor.ai.gateway import ModelGateway, provider_for

    svc = services(request)
    return ModelGateway(
        svc.sf,
        provider_for(svc.settings),
        clock=svc.clock,
        monthly_tokens=svc.settings.ai_monthly_tokens,
    )


@router.get("/ontology/document.{fmt_}", dependencies=[Depends(render_limit)])
def download(request: Request, fmt_: str, o: Owner = Depends(admins)) -> Response:
    """One click from the ⋯ menu: the document as PDF, Word or Markdown, built from the live
    Business Model and the latest run's stored results (no model)."""
    from othor.bm_document import write
    from othor.core import fmt

    if fmt_ not in write.FORMATS:
        return not_found(request, o.site, *GONE)
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        if not service.confirmed(s):
            return not_found(request, o.site, *GONE)
        with fmt.money_style(o.company.currency), fmt.display_tz(o.company.timezone):
            doc, data = write.export(
                s, svc.settings, o.company, fmt_, actor=str(o.viewer.id), today=_today(request, o)
            )
        s.commit()
    name = doc.file_name(fmt_)
    ascii_name = name.encode("ascii", "replace").decode().replace("?", "-")
    return Response(
        data,
        media_type=write.FORMATS[fmt_],
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/ontology/words.pdf", dependencies=[Depends(render_limit)])
def words_pdf(request: Request, o: Owner = Depends(admins)) -> Response:
    """One word, many ways to say it (owner, 6 Dec 2026): each preset word, the ways of writing
    it Othor AI reads as the same word, and what its checks do with a sentence that uses one,
    made from the code's own lists and checks with the company's latest night as examples (no
    model). One event, no content in it."""
    from othor.bm_document import words
    from othor.core import fmt
    from othor.core.events import record_event

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        with fmt.money_style(o.company.currency), fmt.display_tz(o.company.timezone):
            doc = words.build(s, svc.settings, o.company, _today(request, o))
            data = words.to_pdf(doc)
        record_event(
            s,
            actor=str(o.viewer.id),
            action="ontology.words_exported",
            object_type="company",
            object_id=o.company.id,
            after={"format": "pdf", "figure_style": doc.figure_style, "app": doc.app_version},
        )
        s.commit()
    name = doc.file_name
    ascii_name = name.encode("ascii", "replace").decode().replace("?", "-")
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _back(**q: Any) -> RedirectResponse:
    return RedirectResponse("/ontology?" + urlencode({"panel": "document", **q}), 303)


@router.post("/ontology/document", dependencies=CSRF)
async def upload(
    request: Request, file: UploadFile = File(...), o: Owner = Depends(admins)
) -> Response:
    """Drop a document: checked, stored encrypted, read at once (code, then the model for the
    rest); the list opens in place. 10 uploads an hour per company."""
    from othor.bm_document import flow
    from othor.core import ratelimit as rl
    from othor.home import changes as hc

    svc = services(request)
    name = (file.filename or "document").rsplit("/", 1)[-1][:300]
    data = await file.read(flow.MAX_BYTES + 1)
    ok = rl.hit(
        svc.sf,
        rl.Limit("bm_document", 10, dt.timedelta(hours=1)),
        str(o.company.id),
        secret=svc.settings.secret_key.get_secret_value().encode(),
        now=svc.clock(),
    )
    if not ok:
        return _back(error="limited")
    with svc.sf() as s, tenant_scope(o.company.id):
        if not service.confirmed(s):
            return not_found(request, o.site, *GONE)
        try:
            imp = flow.upload(
                s,
                svc.settings,
                svc.key,
                o.company,
                filename=name,
                data=data,
                actor=str(o.viewer.id),
                now=svc.clock(),
                today=_today(request, o),
                gateway=_gateway(request),
                preview=hc.preview_runner(
                    s, svc.key, o.company.id, svc.settings.analytics_path(o.company.id)
                ),
            )
        except flow.Refused as e:
            s.commit()  # a failed import and its event are kept
            return _back(error=e.code, name=name, n=e.n)
        s.commit()
        iid = str(imp.id)
    return _back(**{"import": iid})


@router.post("/ontology/document/{iid}/apply", dependencies=CSRF)
async def apply(request: Request, iid: str, o: Owner = Depends(admins)) -> Response:
    """One Apply: the ticked rows as one Business Model version, with the watches, answers and
    suggestions; the panel closes and the page shows the toast with Undo."""
    from othor.bm_document import flow
    from othor.ontology.service import MetricCeiling
    from othor.web.errors import toast

    form = await request.form()
    ticked = {str(x) for x in form.getlist("row")}
    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        imp = flow.get(s, iid)
        if imp is None:
            return not_found(request, o.site, *GONE)
        if imp.status != "ready":
            return _back(**{"import": iid})
        try:
            v = flow.apply(
                s,
                svc.settings,
                svc.key,
                o.company,
                imp,
                ticked,
                actor=str(o.viewer.id),
                now=svc.clock(),
                today=_today(request, o),
            )
        except flow.Redrafted:
            s.commit()
            return _back(**{"import": iid})
        except MetricCeiling as e:
            s.rollback()
            return toast(request, str(e), 400)
        if v is not None:
            compile_version(s, o.company, actor=str(o.viewer.id))
        s.commit()
    return RedirectResponse(f"/ontology?doc_done={iid}" if v is not None else "/ontology", 303)


@router.post("/ontology/document/{iid}/discard", dependencies=CSRF)
def discard(request: Request, iid: str, o: Owner = Depends(admins)) -> Response:
    from othor.bm_document import flow

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        imp = flow.get(s, iid)
        if imp is None:
            return not_found(request, o.site, *GONE)
        if imp.status == "ready":
            flow.discard(s, svc.settings, imp, actor=str(o.viewer.id))
        s.commit()
    return _back()


@router.post("/ontology/document/{iid}/undo", dependencies=CSRF)
def undo(request: Request, iid: str, o: Owner = Depends(admins)) -> Response:
    """Undo the document's version: every record back, its watches as they were, its questions
    and suggestions open again; the panel says so."""
    from othor.bm_document import flow

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        imp = flow.get(s, iid)
        if imp is None:
            return not_found(request, o.site, *GONE)
        if imp.status == "applied":
            nv = flow.undo(s, imp, actor=str(o.viewer.id), now=svc.clock())
            if nv is not None:
                compile_version(s, o.company, actor=str(o.viewer.id))
        s.commit()
    return _back(**{"import": iid})
