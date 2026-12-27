# SPDX-License-Identifier: Apache-2.0
"""The Othor AI chat's actions (Chat 1.0): a reply, Apply, and a button's choice. Each posts in
place and lands back on the page the chat was opened on, the panel still open (`back`)."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from othor.core import plugins
from othor.core.localtime import local_date
from othor.core.paths import is_local
from othor.core.tenancy import tenant_scope
from othor.web.context import local_path, services
from othor.web.routes.pages import Owner, signed_in
from othor.web.security import check_csrf

router = APIRouter()
CSRF = [Depends(check_csrf)]


def provider_for(settings: Any) -> Any:
    from othor.ai.gateway import provider_for as real

    return real(settings)


def _back(back: str, subject: str) -> str:
    """Only a path on this site, with the chat open (the one redirect check, `local_path`)."""
    return local_path(back, f"/home?panel=othor&subject={subject}")


def with_conversation(url: str, c: Any) -> str:
    """The same address with this conversation open (`c`), replacing any other (0.43)."""
    from urllib.parse import urlencode, urlsplit, urlunsplit

    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k not in ("c", "go")]
    q.append(("c", str(c)))
    return urlunsplit(("", "", u.path, urlencode(q, safe="/:"), ""))


def _about(v: str) -> str:
    """The page the quick panel was opened on, as its chip names it ("Sweep"): a short plain
    name, never more (it goes to the model as where the question was asked)."""
    v = " ".join(str(v or "").split())
    return v if len(v) <= 60 else ""


def _page(page: str, back: str) -> str:
    """The address a question was asked from (0.43.3): the panel's hidden field, else where it
    lands back; a path on this site only, never the Ask page itself."""
    from urllib.parse import urlsplit

    path = urlsplit(str(page or back or "")).path
    if not is_local(path) or path == "/ask":
        return ""
    return path[:200]


def _own(s: Any, o: Owner, c: str) -> Any:
    """The person's own Ask conversation (0.43); None for anyone else's."""
    from othor.chat import history

    return history.own(s, o.viewer.id, c)


@router.post("/othor/reply", dependencies=CSRF)
def reply(
    request: Request,
    subject: str = Form("ask"),
    text: str = Form(""),
    line: str = Form(""),  # the Business Model page's Tell Othor AI line
    back: str = Form(""),
    suggest: str = Form(""),  # 0.28: the goal chat's Suggest a goal (no line, no model)
    c: str = Form(""),  # 0.43: the person's own Ask conversation this follows (none: a new one)
    about: str = Form(""),  # a plug-in page's Ask: where it was asked
    page: str = Form(""),  # 0.43.3: the page the panel is open over (its scope is code's)
    o: Owner = Depends(signed_in),
) -> Response:
    if o.viewer.is_member:  # Members 2.0: a member's chat is their own Ask conversation only
        subject = "ask"
    from othor.ai.gateway import ModelGateway
    from othor.chat import service as chat

    text = text or line
    svc = services(request)
    gw = ModelGateway(
        svc.sf,
        provider_for(svc.settings),
        clock=svc.clock,
        monthly_tokens=svc.settings.ai_monthly_tokens,
    )
    from othor.chat import changes, goals, handoff, proposals

    def hand_off(s: Any, t: Any, got: Any) -> None:
        """M43.5: the chat's own drafting first; when it drafted nothing, the line goes to the
        one loop with this chat's draft tools (its card replaces the empty reply)."""
        if not handoff.drafted_nothing(got):
            return
        handoff.try_draft(
            s,
            gw,
            o.company,
            svc.settings,
            t,
            text,
            actor=str(o.viewer.id),
            today=local_date(o.company, svc.clock()),
            replaces=got if got is not None and got.role == "ai" else None,
        )

    with svc.sf() as s, tenant_scope(o.company.id):
        if proposals.is_subject(subject):  # Home's proposals (M26.4)
            if proposals.subject_ok(s, subject):
                t = chat.thread(s, subject)
                proposals.reply(s, gw, o.company.id, t, text, actor=str(o.viewer.id))
        elif goals.is_subject(subject):  # 0.28: a goal in one line, the rest suggested
            if not goals.subject_ok(s, subject):
                return RedirectResponse(_back(back, "ontology"), 303)
            t = chat.thread(s, subject)
            got = goals.draft(
                s,
                gw,
                o.company,
                svc.settings,
                t,
                text,
                actor=str(o.viewer.id),
                today=local_date(o.company, svc.clock()),
                suggest=bool(suggest),
            )
            if not suggest:
                hand_off(s, t, got)
        elif changes.is_subject(subject):  # Business Model changes (M26.4)
            if not changes.subject_ok(s, subject):
                return RedirectResponse(_back(back, "ontology"), 303)
            t = chat.thread(s, subject)
            got = changes.draft(
                s,
                gw,
                o.company,
                t,
                text,
                actor=str(o.viewer.id),
                today=local_date(o.company, svc.clock()),
                share=_share(request, o),
                admin=o.viewer.role in ("owner", "admin"),
            )
            hand_off(s, t, got)
        elif subject == "ask":  # 0.43: in the person's own conversation (Chat 2.0 history)
            from othor import tools
            from othor.chat import ask, history, turn_job

            if not text.strip():
                return RedirectResponse(_back(back, subject), 303)
            t = history.for_question(s, o.viewer.id, c, text)
            today = local_date(o.company, svc.clock())
            b = ask.begin(s, t, text, now=svc.clock())
            s.commit()  # the question and its placeholder first: the poll shows its progress
            tid, about = t.id, _about(about)
            page = _page(page, back)
            if b is not None and turn_job.background(svc.settings):
                turn_job.start(
                    sf=svc.sf,
                    settings=svc.settings,
                    gateway=gw,
                    company_id=o.company.id,
                    thread_id=tid,
                    begun=b,
                    today=today,
                    actor=str(o.viewer.id),
                    about=about,
                    page=page,
                )
            elif b is not None:
                tctx = tools.Ctx(s, svc.settings, o.company, today)
                ask.finish(
                    s,
                    gw,
                    tctx,
                    t,
                    b,
                    actor=str(o.viewer.id),
                    about=about,
                    progress=ask.progress_writer(svc.sf, o.company.id, b.message_id),
                    page=page,
                )
                s.commit()
            return RedirectResponse(with_conversation(_back(back, subject), tid), 303)
        elif plugins.is_ask_subject(subject):  # Ask v0.1 (M26.6); a plug-in's page Ask (0.29)
            from othor import tools
            from othor.chat import ask

            t = chat.thread(s, subject)
            tctx = tools.Ctx(s, svc.settings, o.company, local_date(o.company, svc.clock()))
            plug = plugins.ask_about(s, subject)
            ask.answer(
                s, gw, tctx, t, text, actor=str(o.viewer.id), about=(plug or {}).get("about", "")
            )
        else:
            t = chat.thread(s, subject)
            got = chat.reply(s, gw, o.company.id, t, text, actor=str(o.viewer.id))
            if subject == "questions" and got is None:  # no set to reshape: the loop
                hand_off(s, t, None)
        s.commit()
    return RedirectResponse(_back(back, subject), 303)


def _share(request: Request, o: Owner) -> Any:
    """The match share of a link between two tables, counted by code through the read-only
    role (0.43, #209); never stored, never sent to a model."""
    from othor.chat import joins
    from othor.engine.context import EngineContext

    svc = services(request)

    def share(j: Any) -> Any:
        from othor.ontology.compiler.catalog import load_catalog

        with svc.sf() as s2, tenant_scope(o.company.id):
            cat = load_catalog(s2)
        ctx = EngineContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
        with tenant_scope(o.company.id):
            return joins.match_share(ctx, o.company.id, cat, j)

    return share


@router.post("/othor/join", dependencies=CSRF)
def link(
    request: Request,
    metric: str = Form(""),
    back: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    """A red number's Link to … (0.43, #225): the link it's waiting for, drafted by code in the
    number's own chat with its match share; nothing changes until Apply."""
    from othor.chat import joins
    from othor.chat import service as chat

    svc = services(request)
    subject = f"ontology:metric:{metric}"
    with svc.sf() as s, tenant_scope(o.company.id):
        j = joins.plan_for(s, metric)
        if j is not None:
            t = chat.thread(s, subject)
            joins.draft(
                s, o.company, t, j, metric, actor=str(o.viewer.id), share=_share(request, o)
            )
            s.commit()
    return RedirectResponse(_back(back, subject), 303)


@router.post("/othor/apply", dependencies=CSRF)
def apply(
    request: Request,
    subject: str = Form("questions"),
    back: str = Form(""),
    decision: str = Form(""),
    only: str = Form(""),
    c: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    from othor.chat import changes, proposals
    from othor.chat import service as chat
    from othor.ontology.compiler import compile_version

    if o.viewer.is_member:  # Members 2.0: a member never applies; their drafts go to To review
        return RedirectResponse(_back(back, "ask"), 303)

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        if subject == "ask":
            got = _own(s, o, c)
            if got is None:
                return RedirectResponse(_back(back, subject), 303)
            t = got
        else:
            t = chat.thread(s, subject)
        if proposals.is_subject(t.subject):
            proposals.apply(
                s,
                o.company,
                t,
                actor=str(o.viewer.id),
                now=svc.clock(),
                decline=decision == "decline",
            )
            s.commit()
            return RedirectResponse(_back(back, subject), 303)
        if changes.is_subject(t.subject):
            changes.apply(
                s,
                o.company,
                t,
                actor=str(o.viewer.id),
                today=local_date(o.company, svc.clock()),
            )
            s.commit()
            return RedirectResponse(_back(back, subject), 303)
        from othor.web import home_view as hv

        today = local_date(o.company, svc.clock())
        before = hv.intelligence_share(s, svc.settings, today)
        done = chat.apply(
            s,
            t,
            actor=str(o.viewer.id),
            now=svc.clock(),
            today=local_date(o.company, svc.clock()),
            only=only or None,
        )
        if done is not None and (done.proposal or {}).get("version"):
            compile_version(s, o.company, actor=str(o.viewer.id))
            # 0.26.2: what answering bought, worked out by code (the night confirms it)
            unlock = {
                str(d)
                for a in (done.proposal or {}).get("applied") or []
                for d in a.get("unblocks") or []
            }
            after = hv.intelligence_share(s, svc.settings, today, unlock)
            if before is not None and after is not None and after > before:
                done.proposal = {**(done.proposal or {}), "intel": [before, after]}
        s.commit()
    return RedirectResponse(_back(back, subject), 303)


@router.post("/othor/choose", dependencies=CSRF)
def choose(
    request: Request,
    subject: str = Form("questions"),
    item: str = Form(""),
    option: str = Form(""),
    back: str = Form(""),
    c: str = Form(""),
    o: Owner = Depends(signed_in),
) -> Response:
    from othor.chat import service as chat

    if o.viewer.is_member:  # Members 2.0: a member's chat is their own Ask conversation only
        subject = "ask"

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        t = _own(s, o, c) if subject == "ask" else chat.thread(s, subject)
        if t is None:
            return RedirectResponse(_back(back, subject), 303)
        chat.choose(s, t, item, option, actor=str(o.viewer.id))
        s.commit()
    return RedirectResponse(_back(back, subject), 303)


@router.get("/othor/preview", response_class=HTMLResponse)
def preview(
    request: Request,
    item: str = "",
    option: str = "",
    subject: str = "",
    rows: str = "",
    limit: int = 6,
    o: Owner = Depends(signed_in),
) -> Response:
    """A choice's real rows (M26.3), read live by code from the choice's own names: the item
    must be a question still open and the option one of its own cards. Never stored, never sent
    to a model (rule 3). A Business Model change's item (`c:<n>`, M26.4) shows today's values
    before and after instead, computed the same way."""
    if item.startswith("c:"):
        return _change_values(request, o, subject, item)
    from othor.chat import questions
    from othor.engine.context import EngineContext
    from othor.home import answers
    from othor.ontology import preview as pv
    from othor.ontology import service
    from othor.ontology.compiler.catalog import load_catalog
    from othor.web.templating import templates

    svc = services(request)
    with svc.sf() as s, tenant_scope(o.company.id):
        q = questions._question(s, item)
        live = q is not None and q.status != "answered"
        nothing = HTMLResponse('<div class="oc-preview"></div>')
        headers = {"Cache-Control": "no-store"}
        # 0.26.2: from what the night stored, no source read
        if live and rows == "1":  # a question from a finding: the records in question
            fp = str((q.unblocks or {}).get("finding") or "")
            if not fp:
                return nothing
            got = pv.finding_rows(s, fp, limit=max(1, min(limit, 8)))
            if got.failed:  # nothing kept with this finding: show nothing, not a note
                return nothing
            return templates.TemplateResponse(
                request, "components/othor_preview.html", {"pv": got}, headers=headers
            )
        card = answers._card(q, option) if live else None
        body = (dict(card.get("change") or {}).get("body") or {}) if card else {}
        if body.get("kind") == "pair" and len(body.get("over") or []) == 2:
            from othor.web.ontology_view import run_data

            a, b = body["over"]
            spec = pv.pair_chart(run_data(s, svc.settings), a, b)
            if spec is None:
                return nothing
            shown = pv.Preview(
                title="The two numbers, last 12 weeks, each from 100", head=[], chart=spec
            )
            shown.note = str(card.get("sub") or "") if card else ""
            return templates.TemplateResponse(
                request, "components/othor_preview.html", {"pv": shown}, headers=headers
            )
        ask = pv.for_change(dict(card.get("change") or {})) if card else None
        if ask is None:
            return nothing
        cat = load_catalog(s)
        records = {(r.type, r.key): dict(r.body) for r in service.active(s)}
    ctx = EngineContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
    with tenant_scope(o.company.id):
        got = pv.read(ctx, o.company.id, records, cat, ask, limit=max(1, min(limit, 8)))
    return templates.TemplateResponse(
        request, "components/othor_preview.html", {"pv": got}, headers={"Cache-Control": "no-store"}
    )


def _change_values(request: Request, o: Owner, subject: str, item: str) -> Response:
    """Today's value before and after a drafted change, for up to three numbers it changes:
    through the read-only role, bounded, logged as a "preview" query (6a3); shown, never
    stored as a value."""
    from othor.chat import changes
    from othor.chat import service as chat
    from othor.home import changes as hc
    from othor.web.templating import templates

    svc = services(request)
    empty = HTMLResponse('<div class="oc-preview"></div>')
    with svc.sf() as s, tenant_scope(o.company.id):
        if not changes.is_subject(subject) or not changes.subject_ok(s, subject):
            return empty
        m = chat.last_set(s, chat.thread(s, subject))
        it = next((i for i in (m.proposal["items"] if m else []) if i.get("id") == item), None)
        if it is None or not it.get("change") or not it.get("high_impact"):
            return empty
        runner = hc.preview_runner(
            s, svc.key, o.company.id, svc.settings.analytics_path(o.company.id)
        )
        eff = hc.effect(
            s,
            o.company,
            it["change"],
            preview=runner,
            today=local_date(o.company, svc.clock()),
            also=changes.needed(m.proposal["items"] if m else [], it),
        )
        s.commit()  # the preview's query log
    return templates.TemplateResponse(
        request,
        "components/othor_values.html",
        {"lines": hc.value_lines(eff), "note": eff.note or ""},
        headers={"Cache-Control": "no-store"},
    )
