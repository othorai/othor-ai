# SPDX-License-Identifier: Apache-2.0
"""Two-step sign-in (0.61, docs/plans/two-factor.md): the step after the email code, Account's
Two-step sign-in, and Settings › Security's "Everyone signs in with two steps".

- Sign-in: when the person has two-step on, or the company asks everyone for it, the email code
  doesn't make a session; a signed cookie (10 minutes) holds who passed it, and /login/two-step
  asks for the app's code (or a recovery code), or sets it up first where the company requires
  it. Only then the session. The email code's rules: 5 tries, a 15-minute lock, the auth limit.
- Account: Turn on (QR code and key, one code, ten recovery codes shown once), Turn off after a
  fresh code; refused while the company requires it. Each swaps the section in place.
- Settings › Security: the super admin and admins switch the requirement; Othor AI's line
  suggests it where a company has admins and doesn't ask yet.

Every action is an event. The key and codes are never logged.
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from othor.core import auth, two_step
from othor.core.models import AppUser, Company, Membership
from othor.core.signing import BadSignature
from othor.core.tenancy import Repo, tenant_scope
from othor.web.context import Services, resolve_site, services
from othor.web.errors import is_htmx, rate_limit, toast
from othor.web.routes.auth import (
    RETURN_COOKIE,
    _digits,
    event,
    page,
    remember_browser,
    resume_path,
    return_path,
)
from othor.web.routes.pages import Owner, signed_in
from othor.web.security import check_csrf, clear_cookie, session_cookie_name, set_cookie

router = APIRouter()

PENDING_COOKIE = "othor_two_step"
PENDING_TTL = 10 * 60
CSRF = [Depends(check_csrf)]
LIMITED = [Depends(check_csrf), Depends(rate_limit("auth"))]
WRONG = "Wrong code. {n} {word} left."
LOCKED = "Too many attempts. Try again in 15 minutes."
REQUIRED_OFF = "{company} asks everyone to sign in with two steps, so it stays on."
NOT_ADMIN = "Only the super admin or an admin can change this."


def _wrong(n: int) -> str:
    return WRONG.format(n=n, word="attempt" if n == 1 else "attempts")


# --- the gate, called where an email code (or a join, or a hand-off) would make a session ------


def needed(svc: Services, user_id: uuid.UUID, company: Company) -> bool:
    return bool(company.require_two_step) or svc.two_step.is_on(user_id)


def hold(request: Request, svc: Services, user_id: uuid.UUID, company_id: uuid.UUID) -> Response:
    """The email code passed: remember who (signed, 10 minutes) and ask for the second step."""
    resp = RedirectResponse("/login/two-step", 303)
    token = svc.signer("two_step").dumps({"u": str(user_id), "c": str(company_id)}, svc.clock())
    set_cookie(request, resp, PENDING_COOKIE, token, max_age=PENDING_TTL)
    return resp


def _pending(request: Request, svc: Services) -> tuple[uuid.UUID, Company] | None:
    site = resolve_site(request)
    if site.company is None:
        return None
    try:
        got = svc.signer("two_step").loads(
            request.cookies.get(PENDING_COOKIE), svc.clock(), PENDING_TTL
        )
        uid, cid = uuid.UUID(str(got["u"])), uuid.UUID(str(got["c"]))
    except (BadSignature, KeyError, ValueError):
        return None
    if cid != site.company.id:
        return None
    with svc.sf() as s, tenant_scope(cid):
        if s.scalars(sa.select(Membership).where(Membership.user_id == uid)).first() is None:
            return None
    return uid, site.company


def _session(request: Request, svc: Services, uid: uuid.UUID, company: Company, how: str) -> str:
    token = svc.auth.create_session(uid, company.id, request.headers.get("user-agent"))
    event(
        svc,
        company.id,
        "auth.signed_in",
        actor=uid,
        object_type="user",
        object_id=uid,
        after={"two_step": how},
    )
    return token


def _signed_in(request: Request, resp: Response, token: str) -> Response:
    svc = services(request)
    if (sess := svc.auth.session_for(token)) is not None:
        remember_browser(request, resp, svc, sess.company_id, sess.user_id)
    set_cookie(
        request,
        resp,
        session_cookie_name(request),
        token,
        max_age=int(auth.SESSION_TTL.total_seconds()),
    )
    clear_cookie(request, resp, PENDING_COOKIE)
    if return_path(request):
        clear_cookie(request, resp, RETURN_COOKIE)
    return resp


# --- /login/two-step ---------------------------------------------------------------------------


def _email(svc: Services, uid: uuid.UUID) -> str:
    with svc.sf() as s:
        u = Repo(s).get(AppUser, uid)
        return u.email if u is not None else ""


def _setup_view(svc: Services, uid: uuid.UUID, company: Company) -> dict[str, Any]:
    secret = svc.two_step.begin(uid)
    return {
        "qr": two_step.qr_svg(two_step.otpauth_uri(secret, _email(svc, uid), company.name)),
        "key": two_step.key_groups(secret),
    }


def _card(request: Request, c: dict[str, Any], status: int = 200) -> HTMLResponse:
    name = "partials/two_step_card.html" if is_htmx(request) else "pages/two_step.html"
    return page(request, name, {"c": c}, status=status)


@router.get("/login/two-step", response_class=HTMLResponse)
def login_two_step(request: Request, recovery: int = 0) -> Response:
    svc = services(request)
    got = _pending(request, svc)
    if got is None:
        return RedirectResponse("/login", 303)
    uid, company = got
    if svc.two_step.is_on(uid):
        return _card(request, {"card": "recovery" if recovery else "code"})
    if not company.require_two_step:  # turned off meanwhile: the email code was enough
        token = _session(request, svc, uid, company, "not asked")
        return _signed_in(
            request, RedirectResponse(resume_path(svc, company.id, request), 303), token
        )
    return _card(
        request, {"card": "setup", "company": company.name, **_setup_view(svc, uid, company)}
    )


def _locked_event(svc: Services, uid: uuid.UUID, company: Company) -> None:
    event(svc, company.id, "auth.two_step_locked", actor=uid, object_type="user", object_id=uid)


@router.post("/login/two-step", response_class=HTMLResponse, dependencies=LIMITED)
async def login_two_step_code(request: Request) -> Response:
    svc = services(request)
    got = _pending(request, svc)
    if got is None:
        return RedirectResponse("/login", 303)
    uid, company = got
    code = _digits(await request.form())
    try:
        svc.two_step.check(uid, code)
    except two_step.WrongCode as e:
        event(svc, company.id, "auth.two_step_failed", actor=uid, object_type="user", object_id=uid)
        return _card(
            request,
            {
                "card": "code",
                "box_state": "error",
                "digits": list(code.ljust(6))[:6],
                "error": _wrong(e.attempts_left),
            },
            400,
        )
    except two_step.Locked:
        _locked_event(svc, uid, company)
        return _card(request, {"card": "code", "box_state": "locked", "error": LOCKED}, 429)
    except two_step.NotOn:
        return RedirectResponse("/login/two-step", 303)
    token = _session(request, svc, uid, company, "app")
    return _signed_in(request, RedirectResponse(resume_path(svc, company.id, request), 303), token)


@router.post("/login/two-step/recovery", response_class=HTMLResponse, dependencies=LIMITED)
async def login_two_step_recovery(request: Request) -> Response:
    svc = services(request)
    got = _pending(request, svc)
    if got is None:
        return RedirectResponse("/login", 303)
    uid, company = got
    code = str((await request.form()).get("recovery") or "")[:40]
    try:
        left = svc.two_step.use_recovery(uid, code)
    except two_step.WrongCode as e:
        event(svc, company.id, "auth.two_step_failed", actor=uid, object_type="user", object_id=uid)
        return _card(
            request,
            {
                "card": "recovery",
                "error": _wrong(e.attempts_left).replace("Wrong code.", "That code doesn’t work."),
            },
            400,
        )
    except two_step.Locked:
        _locked_event(svc, uid, company)
        return _card(request, {"card": "recovery", "box_state": "locked", "error": LOCKED}, 429)
    except two_step.NotOn:
        return RedirectResponse("/login/two-step", 303)
    event(
        svc,
        company.id,
        "auth.recovery_used",
        actor=uid,
        object_type="user",
        object_id=uid,
        after={"codes_left": left},
    )
    token = _session(request, svc, uid, company, "recovery code")
    return _signed_in(request, RedirectResponse(resume_path(svc, company.id, request), 303), token)


@router.post("/login/two-step/setup", response_class=HTMLResponse, dependencies=LIMITED)
async def login_two_step_setup(request: Request) -> Response:
    """Set up at sign-in, where the company asks everyone: the first code turns it on, then the
    session and the ten recovery codes (shown once), Continue to where the sign-in was going."""
    svc = services(request)
    got = _pending(request, svc)
    if got is None:
        return RedirectResponse("/login", 303)
    uid, company = got
    if svc.two_step.is_on(uid):
        return RedirectResponse("/login/two-step", 303)
    code = _digits(await request.form())
    base = {"card": "setup", "company": company.name}
    try:
        codes = svc.two_step.confirm(uid, code)
    except two_step.WrongCode as e:
        return _card(
            request,
            {
                **base,
                **_setup_view(svc, uid, company),
                "box_state": "error",
                "digits": list(code.ljust(6))[:6],
                "error": _wrong(e.attempts_left),
            },
            400,
        )
    except two_step.Locked:
        _locked_event(svc, uid, company)
        return _card(
            request,
            {**base, **_setup_view(svc, uid, company), "box_state": "locked", "error": LOCKED},
            429,
        )
    except two_step.NotOn:
        return RedirectResponse("/login/two-step", 303)
    event(
        svc,
        company.id,
        "auth.two_step_on",
        actor=uid,
        object_type="user",
        object_id=uid,
        after={"at": "sign-in"},
    )
    token = _session(request, svc, uid, company, "set up")
    resp = page(
        request,
        "pages/two_step.html",
        {"c": {"card": "codes", "codes": codes, "next": resume_path(svc, company.id, request)}},
    )
    resp.headers["Cache-Control"] = "no-store"
    return _signed_in(request, resp, token)


# --- Account › Two-step sign-in ----------------------------------------------------------------


def account_view(svc: Services, o: Owner, **extra: Any) -> dict[str, Any]:
    st = svc.two_step.status(o.viewer.id)
    state = "on" if st.on else "off"
    view: dict[str, Any] = {
        "state": state,
        "since": st.on_since,
        "codes_left": st.codes_left,
        "required": bool(o.company.require_two_step),
        "company": o.company.name,
    }
    view.update(extra)
    if view["state"] == "setup":
        secret = svc.two_step.begin(o.viewer.id)
        view["qr"] = two_step.qr_svg(two_step.otpauth_uri(secret, o.viewer.email, o.company.name))
        view["key"] = two_step.key_groups(secret)
    return view


def _section(
    request: Request, svc: Services, o: Owner, status: int = 200, **extra: Any
) -> Response:
    # a wrong or locked code is the same block drawn again in place: htmx swaps only a 2xx, so
    # an htmx request gets 200 (the words say what went wrong); a plain post keeps its status
    resp = page(
        request,
        "partials/account_two_step.html",
        {"ts": account_view(svc, o, **extra)},
        200 if is_htmx(request) else status,
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _ev(svc: Services, o: Owner, action: str, **after: Any) -> None:
    event(
        svc,
        o.company.id,
        action,
        actor=o.viewer.id,
        object_type="user",
        object_id=o.viewer.id,
        after=after or None,
    )


@router.get("/account/two-step", response_class=HTMLResponse)
def account_two_step(request: Request, o: Owner = Depends(signed_in)) -> Response:
    return _section(request, services(request), o)


@router.post("/account/two-step/start", response_class=HTMLResponse, dependencies=CSRF)
def account_two_step_start(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    if svc.two_step.is_on(o.viewer.id):
        return _section(request, svc, o)
    return _section(request, svc, o, state="setup")


@router.post("/account/two-step/cancel", response_class=HTMLResponse, dependencies=CSRF)
def account_two_step_cancel(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    svc.two_step.cancel(o.viewer.id)
    return _section(request, svc, o)


@router.post("/account/two-step/confirm", response_class=HTMLResponse, dependencies=LIMITED)
async def account_two_step_confirm(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    code = _digits(await request.form())
    try:
        codes = svc.two_step.confirm(o.viewer.id, code)
    except two_step.WrongCode as e:
        return _section(
            request,
            svc,
            o,
            400,
            state="setup",
            box_state="error",
            digits=list(code.ljust(6))[:6],
            error=_wrong(e.attempts_left),
        )
    except two_step.Locked:
        return _section(request, svc, o, 429, state="setup", box_state="locked", error=LOCKED)
    except two_step.NotOn:
        return _section(request, svc, o)
    _ev(svc, o, "auth.two_step_on", at="account")
    return _section(request, svc, o, state="codes", codes=codes)


@router.get("/account/two-step/off", response_class=HTMLResponse)
def account_two_step_off_ask(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    if not svc.two_step.is_on(o.viewer.id) or o.company.require_two_step:
        return _section(request, svc, o)
    return _section(request, svc, o, state="off_ask")


@router.post("/account/two-step/off", response_class=HTMLResponse, dependencies=LIMITED)
async def account_two_step_off(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    if o.company.require_two_step:
        return toast(request, REQUIRED_OFF.format(company=o.company.name), 400)
    code = _digits(await request.form())
    try:
        svc.two_step.turn_off(o.viewer.id, code)
    except two_step.WrongCode as e:
        return _section(
            request,
            svc,
            o,
            400,
            state="off_ask",
            box_state="error",
            digits=list(code.ljust(6))[:6],
            error=_wrong(e.attempts_left),
        )
    except two_step.Locked:
        return _section(request, svc, o, 429, state="off_ask", box_state="locked", error=LOCKED)
    except two_step.NotOn:
        return _section(request, svc, o)
    _ev(svc, o, "auth.two_step_off")
    return _section(
        request, svc, o, note="Two-step sign-in is off. You sign in with the email code."
    )


# --- Settings › Security, and Othor AI's line ------------------------------------------------


def counts(svc: Services, company_id: uuid.UUID) -> dict[str, int]:
    """How many people sign in to this company, how many of them with two steps, and how many
    admins (the line shows where there are admins): counted by code."""
    with svc.sf() as s, tenant_scope(company_id):
        rows = s.execute(sa.select(Membership.user_id, Membership.role)).all()
    ids = [r[0] for r in rows]
    return {
        "people": len(ids),
        "on": len(svc.two_step.on_for(ids)),
        "admins": sum(1 for r in rows if r[1] == "admin"),
    }


def suggestion(svc: Services, company: Company, viewer: Any) -> dict[str, int] | None:
    """Othor AI's line (non-negotiable 11): for the super admin and admins, where the company has
    admins and doesn't yet ask everyone for two steps."""
    if company.require_two_step or not getattr(viewer, "is_admin", False):
        return None
    c = counts(svc, company.id)
    return c if c["admins"] else None


def security_view(svc: Services, company: Company, viewer: Any) -> dict[str, Any]:
    c = counts(svc, company.id)
    return {
        "required": bool(company.require_two_step),
        "can_change": bool(getattr(viewer, "is_admin", False)),
        "counts": c if c["people"] > 1 else None,
        "suggestion": suggestion(svc, company, viewer),
    }


@router.post("/settings/two-step", response_class=HTMLResponse, dependencies=CSRF)
async def settings_two_step(request: Request, o: Owner = Depends(signed_in)) -> Response:
    svc = services(request)
    if not o.viewer.is_admin:
        return toast(request, NOT_ADMIN, 403)
    form = await request.form()
    on = str(form.get("value") or "") in ("on", "true", "1")
    with svc.sf() as s, tenant_scope(o.company.id):
        company = Repo(s).get(Company, o.company.id)
        assert company is not None
        before = bool(company.require_two_step)
        if before != on:
            company.require_two_step = on
            s.commit()
        s.refresh(company)
        s.expunge(company)
    if before != on:
        event(
            svc,
            o.company.id,
            "settings.require_two_step",
            actor=o.viewer.id,
            before={"require_two_step": before},
            after={"require_two_step": on},
        )
    if str(form.get("from") or "") == "line":
        sug = {"done": True} if on else suggestion(svc, company, o.viewer)
        return page(request, "partials/two_step_line.html", {"sug": sug})
    return page(
        request, "partials/settings_security.html", {"sec": security_view(svc, company, o.viewer)}
    )
