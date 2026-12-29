# SPDX-License-Identifier: Apache-2.0
"""Continue with Google on /signup (owner, 22 Dec 2026; docs/security.md §9): only where Google
OAuth is set up and sign-up is open; scopes `openid email profile`; back through the Sheets
flow's one registered redirect, told apart by a state signed for its own purpose and bound to the
browser; an address Google hasn't confirmed is refused; an existing account signs in; a new one
goes on to the choose step with nothing stored. Google's endpoints are stubbed at the transport
(the one outbound client, so its host allow-list still applies)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from othor.core.http import outbound_client
from othor.core.models import AppUser
from othor.web.routes import google_signin
from tests.web.conftest import BASE, ROOT, Env, make_env, signup

CALLBACK = f"{ROOT}/sources/google/callback"
TOKEN = "ya29.secret-access-token"


@pytest.fixture
def genv(tmp_path: Path) -> Iterator[Env]:
    with make_env(tmp_path, signup="open", trial_days=14) as e:
        s = e.app.state.services.settings  # type: ignore[attr-defined]
        s.google_client_id = "cid.apps.googleusercontent.com"
        s.google_client_secret = SecretStr("client-secret")
        yield e


def _google(
    monkeypatch: pytest.MonkeyPatch, info: dict[str, Any], scope: str = "openid email profile"
) -> list[httpx.Request]:
    """Google's token and userinfo endpoints, stubbed; returns the requests made."""
    seen: list[httpx.Request] = []

    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "oauth2.googleapis.com":
            body = {"access_token": TOKEN, "id_token": "x.y.z", "scope": scope, "expires_in": 3599}
            return httpx.Response(200, json=body)
        assert req.headers["authorization"] == f"Bearer {TOKEN}"
        return httpx.Response(200, json=info)

    monkeypatch.setattr(
        google_signin, "_http", lambda: outbound_client(transport=httpx.MockTransport(answer))
    )
    return seen


def _start(e: Env) -> str:
    e.csrf(f"{ROOT}/signup")
    r = e.client.get(f"{ROOT}/signup/google", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(
        "https://accounts.google.com/o/oauth2/v2/auth?"
    )
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["scope"] == ["openid email profile"] and q["redirect_uri"] == [CALLBACK]
    assert q["client_id"] == ["cid.apps.googleusercontent.com"]
    return q["state"][0]


def _back(e: Env, state: str, **extra: str) -> httpx.Response:
    q = {"code": "4/abc", "state": state, **extra}
    return e.client.get(CALLBACK, params=q, follow_redirects=False)


NADIA = {"email": "Nadia@Lamp.example", "email_verified": True, "name": "Nadia Brennan"}


def test_the_button_only_where_google_is_set_up(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as e:
        page = e.client.get(f"{ROOT}/signup").text
        assert "Continue with Google" not in page and "or-line" not in page
        r = e.client.get(f"{ROOT}/signup/google", follow_redirects=False)
        assert r.headers["location"] == f"{ROOT}/signup"


def test_the_sign_up_screen(genv: Env) -> None:
    page = genv.client.get(f"{ROOT}/signup").text
    for words in ("Sign up for Othor AI", "14-day free trial · no credit card needed.",
                  "Continue with Google", '<p class="or-line">or</p>', "Your name", "Work email",
                  ">Sign up<", "Already on Othor AI?"):  # fmt: skip
        assert words in page, words
    assert page.index("Continue with Google") < page.index("Your name")
    assert 'href="/signup/google"' in page and "Company name" not in page


def test_a_new_person_goes_on_to_choose_with_nothing_stored(
    genv: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    seen = _google(monkeypatch, NADIA)
    caplog.set_level(logging.DEBUG)
    r = _back(genv, _start(genv))
    assert r.status_code == 303 and r.headers["location"] == "/signup/choose"
    form = dict(parse_qs(seen[0].content.decode()))
    assert form["code"] == ["4/abc"] and form["redirect_uri"] == [CALLBACK]
    assert str(seen[1].url) == google_signin.USERINFO_URL
    sent = len(genv.relay.outbox)
    page = genv.client.get(f"{ROOT}/signup/choose").text
    assert "Welcome, Nadia. What’s your company called?" in page  # no samples on this install
    assert len(genv.relay.outbox) == sent  # Google confirmed the address: no code
    with genv.app.state.services.sf() as s:  # type: ignore[attr-defined]
        assert s.scalar(sa.select(AppUser.id).where(AppUser.email == "nadia@lamp.example")) is None
    assert TOKEN not in caplog.text and "client-secret" not in caplog.text
    # their own company, then its address: the account is made then, as the person
    tok = genv.csrf(f"{ROOT}/signup/choose")
    r = genv.client.post(f"{ROOT}/signup/choose", data={"csrf": tok, "company": "Lamp Co"},
                         follow_redirects=False)  # fmt: skip
    assert r.headers["location"] == "/signup/address"
    r = genv.client.post(f"{ROOT}/signup/address", data={"csrf": tok, "slug": "lampco",
                         "website": "", "fy": "1", "currency": "USD", "tz": "America/New_York"},
                         follow_redirects=False)  # fmt: skip
    assert r.headers["location"].startswith(f"http://lampco.{BASE}/auth/handoff?t=")
    with genv.app.state.services.sf() as s:  # type: ignore[attr-defined]
        user = s.scalars(sa.select(AppUser).where(AppUser.email == "nadia@lamp.example")).one()
        assert user.name == "Nadia Brennan"


def test_an_address_google_hasnt_confirmed_is_refused(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    for verified in (False, None, "true"):
        _google(monkeypatch, {**NADIA, "email_verified": verified})
        r = _back(genv, _start(genv))
        assert r.status_code == 400 and "Google hasn’t confirmed this email address." in r.text
        assert (
            genv.client.get(f"{ROOT}/signup/choose", follow_redirects=False).headers["location"]
            == "/signup"
        )


def test_an_existing_account_chooses_or_starts_a_new_company(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner, 23 Dec 2026: from Sign up, an email that already has a company is offered its
    companies and "Start a new company", never signed straight in with no way to make another."""
    signup(genv, email="uk@indigothread.example")
    genv.client.cookies.clear()
    _google(monkeypatch, {**NADIA, "email": "uk@indigothread.example"})
    r = _back(genv, _start(genv))
    assert r.status_code == 303 and r.headers["location"] == "/login/choose"
    page = genv.client.get(f"{ROOT}/login/choose").text
    assert "Indigo Thread" in page and "Start a new company" in page
    assert 'formaction="/login/choose/new"' in page
    tok = genv.csrf(f"{ROOT}/login/choose")
    r = genv.client.post(f"{ROOT}/login/choose", data={"csrf": tok, "slug": "indigothread"},
                         follow_redirects=False)  # fmt: skip
    assert r.headers["location"].startswith(f"http://indigothread.{BASE}/auth/handoff?t=")


def test_start_a_new_company_goes_on_to_choose(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    signup(genv, email="uk@indigothread.example")
    genv.client.cookies.clear()
    _google(monkeypatch, {**NADIA, "email": "uk@indigothread.example"})
    _back(genv, _start(genv))
    tok = genv.csrf(f"{ROOT}/login/choose")
    r = genv.client.post(f"{ROOT}/login/choose/new", data={"csrf": tok}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/signup/choose"
    r = genv.client.get(f"{ROOT}/signup/choose", follow_redirects=False)
    assert r.status_code == 200 and "Start free trial" in r.text
    # without the signed choose cookie there is nothing to start
    genv.client.cookies.clear()
    tok = genv.csrf(f"{ROOT}/login")
    r = genv.client.post(f"{ROOT}/login/choose/new", data={"csrf": tok}, follow_redirects=False)
    assert r.headers["location"].endswith("/login")


def test_a_state_from_another_browser_or_too_old_is_not_ours(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _google(monkeypatch, NADIA)
    state = _start(genv)
    genv.client.cookies.clear()  # another browser: another CSRF token
    genv.client.get(f"{ROOT}/signup")
    assert _back(genv, state).status_code == 404
    state = _start(genv)
    genv.clock.tick(minutes=31)
    assert _back(genv, state).status_code == 404
    assert seen == []  # nothing exchanged


def test_more_than_was_asked_is_refused(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _google(monkeypatch, NADIA, scope="openid email profile https://www.googleapis.com/auth/drive")
    r = _back(genv, _start(genv))
    assert r.status_code == 400 and "Google sign-in didn’t finish." in r.text


def test_cancelled_at_google_goes_back_to_the_form(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _google(monkeypatch, NADIA)
    r = genv.client.get(
        CALLBACK, params={"error": "access_denied", "state": _start(genv)}, follow_redirects=False
    )
    assert r.status_code == 303 and r.headers["location"] == "/signup" and seen == []


def test_a_sheets_state_still_goes_to_its_company(genv: Env) -> None:
    """The purposes are told apart: a Sheets state never reads as a sign-in, and back again."""
    svc = genv.app.state.services  # type: ignore[attr-defined]
    sheets = svc.signer("google-oauth").dumps({"c": "x", "s": "indigothread"}, svc.clock())
    r = genv.client.get(CALLBACK, params={"code": "c", "state": sheets}, follow_redirects=False)
    assert r.headers["location"].startswith(f"http://indigothread.{BASE}/sources/google/finish?")
