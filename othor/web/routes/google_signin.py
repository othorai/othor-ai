# SPDX-License-Identifier: Apache-2.0
"""Continue with Google on /signup (owner, 22 Dec 2026; docs/security.md §9).

Only where Google OAuth is set up (the Sheets connector's client, `google_client_id` and its
secret) and sign-up is open. The scopes are `openid email profile` only: Othor AI reads the
person's name and email address from Google's userinfo endpoint through the one outbound client,
and refuses an address Google hasn't confirmed (`email_verified`).

Google allows no wildcard redirect, so the sign-in returns to the one redirect already registered
for Sheets, `/sources/google/callback` on the root host; that route hands a state signed for the
purpose `google-signin` here, and everything else to the Sheets flow. The state lives 30 minutes
and is bound to the browser's CSRF token. No token is stored or logged: the access token is used
once, for the userinfo call, and dropped.

An email that already has an account signs in to its company (as the email code would); a new one
goes on to the choose step, verified, with nothing stored until a company or a sample is made.

Sign in with Google (owner, 22 Dec 2026): the same flow from othor.ai's Sign in (`/login/google`)
and from a company's own sign-in page (`/login/google?to=<slug>`), told apart by a mode in the
signed state (`m`: `login`, and `to` for one company). One company: handed off to its host (the
60-second hand-off, then the second step where it is on); several: Choose a company
(`/login/choose`, a signed cookie with the email, 10 minutes); none: on to the choose step as a
new sign-up. From Sign up, an email with any company also gets Choose a company; there, and from
Sign in, "Start a new company" goes on to the choose step with the same confirmed email (owner,
23 Dec 2026: the list had no way to make another company). Every hand-off passes the
email-code sign-in's own member check (`auth._is_member`)
at the moment it is made, so a removed person or a deleted company is never handed off.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any
from urllib.parse import urlencode

import httpx
import sqlalchemy as sa
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response

from othor.core.http import outbound_client
from othor.core.models import AppUser, Company, Membership
from othor.core.names import name_problem
from othor.core.tenancy import system_scope
from othor.web.context import SLUG_RE, company_url, initials, resolve_site, root_url, services
from othor.web.security import check_csrf, clear_cookie, set_cookie

log = logging.getLogger("othor.web")
router = APIRouter(include_in_schema=False)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - an endpoint, not a secret
USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
SCOPES = ("openid", "email", "profile")
# what Google may say it granted for those three (it names two of them by URL)
GRANTED_OK = frozenset(
    {
        *SCOPES,
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    }
)
PURPOSE = "google-signin"  # the signed state's purpose, told apart from the Sheets flow's
STATE_S = 1800  # 30 minutes, as the Sheets flow's (#195)
FAILED = "Google sign-in didn’t finish. Try again, or sign up with your email."
UNVERIFIED = "Google hasn’t confirmed this email address. Sign up with your email instead."
LOGIN_FAILED = "Google sign-in didn’t finish. Try again, or enter your company’s address."
LOGIN_UNVERIFIED = (
    "Google hasn’t confirmed this email address. Enter your company’s address to get a code."
)
CHOOSE_COOKIE = "othor_google_choose"  # root host: the Google-confirmed email, signed
CHOOSE_PURPOSE = "google-choose"
CHOOSE_S = 600  # 10 minutes to pick a company


class GoogleRefused(ValueError):
    """Google's answer can't be used (a scope we didn't ask for, no email)."""


def _http() -> httpx.Client:
    """The one outbound client (tests swap it for a stub transport)."""
    return outbound_client()


def available(settings: Any) -> bool:
    """Continue with Google is offered: its OAuth client is set up and sign-up is open."""
    return bool(
        settings.signup == "open"
        and settings.google_client_id
        and settings.google_client_secret.get_secret_value()
    )


def callback_url(request: Request) -> str:
    """The redirect registered at Google for Sheets, reused (no console change)."""
    return root_url(request, "/sources/google/callback")


def _bind(csrf: str) -> str:
    """The state names the browser's CSRF token by a short hash, never the token itself."""
    return hashlib.sha256(("google-signin|" + csrf).encode()).hexdigest()[:24]


def state_for(request: Request, mode: str = "signup", to: str = "") -> str:
    """`mode` `login` for Sign in (with `to`, one company's slug, from its own sign-in page)."""
    svc = services(request)
    data: dict[str, Any] = {"b": _bind(request.state.csrf)}
    if mode == "login":
        data["m"] = "login"
        if to:
            data["to"] = to
    return svc.signer(PURPOSE).dumps(data, svc.clock())


def read_state(request: Request, state: str) -> dict[str, Any] | None:
    """The sign-in's state, signed for this purpose, in time and from this browser; else None
    (the Sheets flow's states are signed for another purpose, so they never read here)."""
    svc = services(request)
    try:
        data = svc.signer(PURPOSE).loads(state, svc.clock(), STATE_S)
    except Exception:
        return None
    return data if data.get("b") == _bind(request.state.csrf) else None


def authorize_url(settings: Any, redirect_uri: str, state: str) -> str:
    q = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "prompt": "select_account",
        "include_granted_scopes": "false",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(q)}"


def profile(settings: Any, code: str, redirect_uri: str) -> dict[str, Any]:
    """The code exchanged for an access token, then the person's name and email from userinfo.
    The token is used for that one call and dropped."""
    with _http() as client:
        r = client.post(
            TOKEN_URL,
            data={
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret.get_secret_value(),
            },
        )
        r.raise_for_status()
        got = r.json()
        granted = set(str(got.get("scope", "")).split())
        if granted - GRANTED_OK:
            raise GoogleRefused("Google granted more than openid email profile")
        token = str(got.get("access_token") or "")
        if not token:
            raise GoogleRefused("no access token")
        u = client.get(USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
        u.raise_for_status()
        info = u.json()
    if not isinstance(info, dict) or not info.get("email"):
        raise GoogleRefused("no email")
    return info


@router.get("/signup/google")
def start(request: Request) -> Response:
    """Continue with Google: off to Google's account chooser, on the root host only."""
    site = resolve_site(request)
    svc = services(request)
    if not site.is_root or not available(svc.settings):
        return RedirectResponse(root_url(request, "/signup"), 303)
    url = authorize_url(svc.settings, callback_url(request), state_for(request))
    return RedirectResponse(url, 303)


@router.get("/login/google")
def start_login(request: Request, to: str = "") -> Response:
    """Sign in with Google, from othor.ai's Sign in or (`to`) a company's own sign-in page; the
    root host only, as sign-up's."""
    site = resolve_site(request)
    svc = services(request)
    if not site.is_root or not available(svc.settings):
        return RedirectResponse(root_url(request, "/login"), 303)
    to = to if SLUG_RE.match(to) else ""
    url = authorize_url(svc.settings, callback_url(request), state_for(request, "login", to))
    return RedirectResponse(url, 303)


def their_companies(svc: Any, email: str) -> list[dict[str, Any]]:
    """The companies this email can sign in to, newest first: their own companies; sample copies
    only when there is no own one. Only where to look: the hand-off itself asks the email-code
    sign-in's member check."""
    with svc.sf() as s, system_scope("google sign-in: whose account"):
        rows = s.execute(
            sa.select(Company.id, Company.slug, Company.name, Company.origin)
            .join(Membership, Membership.company_id == Company.id)
            .join(AppUser, AppUser.id == Membership.user_id)
            .where(AppUser.email == email, Company.deleted_at.is_(None))
            .order_by(Company.created_at.desc())
        ).all()
    own = [r for r in rows if r[3] is None]
    return [{"id": r[0], "slug": r[1], "name": r[2]} for r in (own or rows)]


def hand_off(request: Request, email: str, company_id: uuid.UUID, slug: str) -> Response | None:
    """Signed in at the company's host, as a code would (the 60-second hand-off; the second step
    is asked there). None when the email-code sign-in's member check says no."""
    from othor.web.routes import auth as auth_routes

    svc = services(request)
    user = auth_routes._is_member(svc, company_id, email)
    if user is None:
        return None
    handoff = svc.auth.create_handoff(user.id, company_id)
    return RedirectResponse(company_url(request, slug, f"/auth/handoff?t={handoff}"), 303)


def _refuse(request: Request, login: bool, words: str) -> Response:
    from othor.web.routes import auth as auth_routes

    if login:
        return auth_routes.root_address(request, google_error=words)
    return auth_routes.signup_form(request, {"form": words}, status=400)


def finish(
    request: Request, code: str, error: str, state: dict[str, Any] | None = None
) -> Response:
    """Google came back with a state of ours (checked by the caller): sign in, choose a company,
    or on to the choose step as a new sign-up."""
    from othor.web.routes import auth as auth_routes

    svc = services(request)
    state = state or {}
    login = state.get("m") == "login"
    to = str(state.get("to") or "")
    if error or not code:  # cancelled in Google's chooser: back to the form, nothing said
        back = company_url(request, to, "/login") if to else ("/login" if login else "/signup")
        return RedirectResponse(back, 303)
    try:
        info = profile(svc.settings, code, callback_url(request))
    except (httpx.HTTPError, GoogleRefused, ValueError) as e:
        log.warning("google sign-in failed: %s", type(e).__name__)  # never the token or email
        return _refuse(request, login, LOGIN_FAILED if login else FAILED)
    if info.get("email_verified") is not True:
        return _refuse(request, login, LOGIN_UNVERIFIED if login else UNVERIFIED)
    email = str(info["email"]).strip().lower()
    if not login:
        request.state.signup_step = "google"  # the website's step counter (a number only)
    places = their_companies(svc, email)
    if to:  # from a company's own sign-in page: that company, or its page says so
        hit = [p for p in places if p["slug"] == to]
        done = hand_off(request, email, hit[0]["id"], to) if hit else None
        return done or RedirectResponse(company_url(request, to, "/login?google=none"), 303)
    name = str(info.get("name") or info.get("given_name") or "").strip()
    if not name or name_problem(name):
        name = email.split("@")[0]
    if login and len(places) == 1:
        done = hand_off(request, email, places[0]["id"], places[0]["slug"])
        return done or _refuse(request, login, LOGIN_FAILED if login else FAILED)
    if places:  # several from Sign in, or any from Sign up: choose one, or start a new company
        resp = RedirectResponse("/login/choose", 303)
        mark = svc.signer(CHOOSE_PURPOSE).dumps({"email": email, "name": name}, svc.clock())
        set_cookie(request, resp, CHOOSE_COOKIE, mark, max_age=CHOOSE_S)
        return resp
    if login:
        request.state.signup_step = "google"  # no account yet: on to sign up
    data = {"name": name, "email": email, "verified": True, "via": "google"}
    resp = RedirectResponse("/signup/choose", 303)
    auth_routes._set_signup(request, resp, svc, data)
    return resp


def _chosen(request: Request) -> dict[str, Any]:
    svc = services(request)
    try:
        got = svc.signer(CHOOSE_PURPOSE).loads(
            request.cookies.get(CHOOSE_COOKIE), svc.clock(), CHOOSE_S
        )
    except Exception:
        return {}
    return got if isinstance(got, dict) else {}


def _chosen_email(request: Request) -> str | None:
    return str(_chosen(request).get("email") or "") or None


def choose_company_page(request: Request, email: str, places: list[dict[str, Any]]) -> Response:
    from othor.web.routes import auth as auth_routes

    base = services(request).settings.base_domain
    shown = [
        {**p, "initials": initials(p["name"]), "address": f"{p['slug']}.{base}"} for p in places
    ]
    return auth_routes.page(request, "pages/login_choose.html", {"email": email, "places": shown})


@router.get("/login/choose")
def login_choose(request: Request) -> Response:
    """Choose a company: the Google-confirmed email is part of more than one."""
    site = resolve_site(request)
    email = _chosen_email(request) if site.is_root else None
    if not email:
        return RedirectResponse(root_url(request, "/login"), 303)
    places = their_companies(services(request), email)
    if not places:
        return RedirectResponse("/login", 303)
    return choose_company_page(request, email, places)


@router.post("/login/choose", dependencies=[Depends(check_csrf)])
def login_choose_submit(request: Request, slug: str = Form("")) -> Response:
    """One click: handed off to the company picked, if the email is still part of it."""
    site = resolve_site(request)
    email = _chosen_email(request) if site.is_root else None
    if not email:
        return RedirectResponse(root_url(request, "/login"), 303)
    places = their_companies(services(request), email)
    hit = [p for p in places if p["slug"] == slug]
    done = hand_off(request, email, hit[0]["id"], slug) if hit else None
    if done is None:
        return RedirectResponse("/login/choose", 303)
    clear_cookie(request, done, CHOOSE_COOKIE)
    return done


@router.post("/login/choose/new", dependencies=[Depends(check_csrf)])
def login_choose_new(request: Request) -> Response:
    """Start a new company (owner, 23 Dec 2026): the Google-confirmed email goes on to the choose
    step as a sign-up, as a new address would; its companies stay as they are."""
    from othor.web.routes import auth as auth_routes

    site = resolve_site(request)
    got = _chosen(request) if site.is_root else {}
    email = str(got.get("email") or "")
    if not email:
        return RedirectResponse(root_url(request, "/login"), 303)
    name = str(got.get("name") or "").strip()
    if not name or name_problem(name):
        name = email.split("@")[0]
    request.state.signup_step = "google"  # the website's step counter (a number only)
    data = {"name": name, "email": email, "verified": True, "via": "google"}
    resp = RedirectResponse("/signup/choose", 303)
    auth_routes._set_signup(request, resp, services(request), data)
    clear_cookie(request, resp, CHOOSE_COOKIE)
    return resp
