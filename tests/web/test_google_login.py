# SPDX-License-Identifier: Apache-2.0
"""Sign in with Google (owner, 22 Dec 2026; docs/security.md §9u): othor.ai's Sign in and a
company's own sign-in page offer Continue with Google where Google OAuth is set up. The flow is
sign-up's (the one registered redirect, a state signed for `google-signin`, bound to the browser,
30 minutes, `openid email profile` only, `email_verified` required), with a mode in the state:
one company hands off to its host, several show Choose a company, none goes on to sign up. Every
hand-off passes the email-code sign-in's member check, and the second step is still asked."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from othor.core.http import outbound_client
from othor.core.models import AppUser, Company, Membership
from othor.core.tenancy import system_scope, tenant_scope
from othor.web.routes import google_signin
from tests.web.conftest import BASE, ROOT, Env, make_env, signup

CALLBACK = f"{ROOT}/sources/google/callback"
UK = "uk@indigothread.example"
INFO = {"email": "UK@IndigoThread.example", "email_verified": True, "name": "Uday Kamath"}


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
    seen: list[httpx.Request] = []

    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "ya29.t", "scope": scope})
        return httpx.Response(200, json=info)

    monkeypatch.setattr(
        google_signin, "_http", lambda: outbound_client(transport=httpx.MockTransport(answer))
    )
    return seen


def _start(e: Env, to: str = "") -> str:
    e.csrf(f"{ROOT}/login")
    url = f"{ROOT}/login/google" + (f"?to={to}" if to else "")
    r = e.client.get(url, follow_redirects=False)
    assert r.status_code == 303, r.text
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["scope"] == ["openid email profile"] and q["redirect_uri"] == [CALLBACK]
    return q["state"][0]


def _back(e: Env, state: str) -> httpx.Response:
    return e.client.get(CALLBACK, params={"code": "4/abc", "state": state}, follow_redirects=False)


def _sf(e: Env) -> Any:
    return e.app.state.services.sf  # type: ignore[attr-defined]


def _company(e: Env, slug: str) -> uuid.UUID:
    with _sf(e)() as s, system_scope("test"):
        return s.scalars(sa.select(Company.id).where(Company.slug == slug)).one()


def _add_member(e: Env, slug: str, email: str = UK) -> None:
    cid = _company(e, slug)
    with _sf(e)() as s, system_scope("test"):
        uid = s.scalars(sa.select(AppUser.id).where(AppUser.email == email)).one()
    with tenant_scope(cid), _sf(e)() as s, s.begin():
        s.add(Membership(company_id=cid, workspace_id=cid, user_id=uid, role="admin"))


def _two_companies(e: Env) -> None:
    signup(e)
    e.client.cookies.clear()
    signup(e, name="Nadia Brennan", email="nadia@lamp.example", company="Lamp Co", slug="lampco")
    e.client.cookies.clear()
    _add_member(e, "lampco")


def test_the_button_only_where_google_is_set_up(tmp_path: Path) -> None:
    with make_env(tmp_path, signup="open") as e:
        page = e.client.get(f"{ROOT}/login").text
        assert "Continue with Google" not in page and "or-line" not in page
        r = e.client.get(f"{ROOT}/login/google", follow_redirects=False)
        assert r.headers["location"] == f"{ROOT}/login"
        signup(e)
        page = e.client.get(e.host("indigothread") + "/login").text
        assert "Continue with Google" not in page


def test_the_sign_in_screen(genv: Env) -> None:
    page = genv.client.get(f"{ROOT}/login").text
    lede = "Continue with Google, or enter your company’s address."
    for words in ("Sign in", lede, "Continue with Google",
                  '<p class="or-line">or</p>', "Company address", ">Continue<"):  # fmt: skip
        assert words in page, words
    assert 'href="/login/google"' in page
    assert page.index("Continue with Google") < page.index("Company address")


def test_one_company_hands_off(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    signup(genv)
    genv.client.cookies.clear()
    _google(monkeypatch, INFO)
    r = _back(genv, _start(genv))
    assert r.status_code == 303
    assert r.headers["location"].startswith(f"http://indigothread.{BASE}/auth/handoff?t=")
    r = genv.client.get(r.headers["location"], follow_redirects=False)
    assert r.status_code == 303 and "/login" not in r.headers["location"]
    assert any(e.action == "auth.signed_in" for e in genv.events())


def test_several_companies_choose_then_hand_off(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_companies(genv)
    _google(monkeypatch, INFO)
    r = _back(genv, _start(genv))
    assert r.status_code == 303 and r.headers["location"] == "/login/choose"
    page = genv.client.get(f"{ROOT}/login/choose").text
    lede = f"{UK} is part of these companies. Sign in to one, or start a new one."
    for words in ("Choose a company", lede, "Start a new company",
                  "Indigo Thread Co.", f"indigothread.{BASE}", "Lamp Co", f"lampco.{BASE}",
                  "Use a different account"):  # fmt: skip
        assert words in page, words
    tok = genv.csrf(f"{ROOT}/login/choose")
    r = genv.client.post(
        f"{ROOT}/login/choose", data={"csrf": tok, "slug": "lampco"}, follow_redirects=False
    )
    assert r.headers["location"].startswith(f"http://lampco.{BASE}/auth/handoff?t=")
    r = genv.client.get(r.headers["location"], follow_redirects=False)
    assert r.status_code == 303 and "/login" not in r.headers["location"]
    # the pick is gone once used; a company they're not part of is never handed off
    assert genv.client.get(f"{ROOT}/login/choose", follow_redirects=False).status_code == 303


def test_choose_refuses_a_company_they_are_not_part_of(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_companies(genv)
    signup(genv, name="Other", email="o@other.example", company="Other Co", slug="otherco")
    genv.client.cookies.clear()
    _google(monkeypatch, INFO)
    _back(genv, _start(genv))
    tok = genv.csrf(f"{ROOT}/login/choose")
    r = genv.client.post(
        f"{ROOT}/login/choose", data={"csrf": tok, "slug": "otherco"}, follow_redirects=False
    )
    assert r.headers["location"] == "/login/choose"


def test_no_account_goes_on_to_sign_up(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _google(monkeypatch, {**INFO, "email": "new@lamp.example", "name": "Nadia Brennan"})
    r = _back(genv, _start(genv))
    assert r.status_code == 303 and r.headers["location"] == "/signup/choose"
    page = genv.client.get(f"{ROOT}/signup/choose").text
    assert "Welcome, Nadia." in page
    with _sf(genv)() as s:
        assert s.scalar(sa.select(AppUser.id).where(AppUser.email == "new@lamp.example")) is None


def test_a_removed_member_is_refused_like_the_code_sign_in(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_companies(genv)
    _google(monkeypatch, INFO)
    _back(genv, _start(genv))  # several: the choose page
    cid = _company(genv, "lampco")
    with tenant_scope(cid), _sf(genv)() as s, s.begin():  # removed from Lamp Co meanwhile
        s.execute(
            sa.delete(Membership).where(
                Membership.user_id.in_(sa.select(AppUser.id).where(AppUser.email == UK))
            )
        )
    tok = genv.csrf(f"{ROOT}/login/choose")
    r = genv.client.post(
        f"{ROOT}/login/choose", data={"csrf": tok, "slug": "lampco"}, follow_redirects=False
    )
    assert r.headers["location"] == "/login/choose"
    page = genv.client.get(f"{ROOT}/login/choose", follow_redirects=False)
    assert page.status_code == 200 and "lampco." not in page.text  # only Indigo left
    # from Lamp Co's own sign-in page: refused there, as the code sign-in says it
    r = _back(genv, _start(genv, to="lampco"))
    assert r.headers["location"] == f"http://lampco.{BASE}/login?google=none"
    page = genv.client.get(r.headers["location"])
    assert page.status_code == 400 and "This Google account isn’t part of Lamp Co." in page.text


def test_a_deleted_company_is_not_offered(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _two_companies(genv)
    cid = _company(genv, "lampco")
    with system_scope("test"), _sf(genv)() as s, s.begin():
        s.get(Company, cid).deleted_at = genv.clock()  # type: ignore[union-attr]
    _google(monkeypatch, INFO)
    r = _back(genv, _start(genv))
    assert r.headers["location"].startswith(f"http://indigothread.{BASE}/auth/handoff?t=")


def test_from_a_company_page_back_to_that_company(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_companies(genv)
    page = genv.client.get(genv.host("lampco") + "/login").text
    assert "Continue with Google" in page and f'href="{ROOT}/login/google?to=lampco"' in page
    _google(monkeypatch, INFO)
    r = _back(genv, _start(genv, to="lampco"))
    assert r.headers["location"].startswith(f"http://lampco.{BASE}/auth/handoff?t=")


def test_two_step_is_still_asked(genv: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    signup(genv)
    genv.client.cookies.clear()
    cid = _company(genv, "indigothread")
    with system_scope("test"), _sf(genv)() as s, s.begin():
        s.get(Company, cid).require_two_step = True  # type: ignore[union-attr]
    _google(monkeypatch, INFO)
    r = _back(genv, _start(genv))
    r = genv.client.get(r.headers["location"], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login/two-step"
    home = genv.client.get(genv.host("indigothread") + "/home", follow_redirects=False)
    assert home.headers["location"] == "/login"  # no session before the second step


def test_a_state_from_another_browser_or_too_old_is_not_ours(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _google(monkeypatch, INFO)
    state = _start(genv)
    genv.client.cookies.clear()
    genv.client.get(f"{ROOT}/login")
    assert _back(genv, state).status_code == 404
    state = _start(genv)
    genv.clock.tick(minutes=31)
    assert _back(genv, state).status_code == 404
    assert seen == []


def test_more_than_asked_or_unconfirmed_is_refused(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    signup(genv)
    genv.client.cookies.clear()
    _google(monkeypatch, INFO, scope="openid email profile https://www.googleapis.com/auth/drive")
    r = _back(genv, _start(genv))
    assert r.status_code == 400 and "Google sign-in didn’t finish." in r.text
    assert "Company address" in r.text
    _google(monkeypatch, {**INFO, "email_verified": False})
    r = _back(genv, _start(genv))
    assert r.status_code == 400 and "Google hasn’t confirmed this email address." in r.text
    assert "/auth/handoff" not in r.headers.get("location", "")


def test_cancelled_at_google_goes_back_to_sign_in(
    genv: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _google(monkeypatch, INFO)
    r = genv.client.get(
        CALLBACK, params={"error": "access_denied", "state": _start(genv)}, follow_redirects=False
    )
    assert r.headers["location"] == "/login"


def test_a_sheets_state_still_goes_to_its_company(genv: Env) -> None:
    svc = genv.app.state.services  # type: ignore[attr-defined]
    sheets = svc.signer("google-oauth").dumps({"c": "x", "s": "indigothread"}, svc.clock())
    r = genv.client.get(CALLBACK, params={"code": "c", "state": sheets}, follow_redirects=False)
    assert r.headers["location"].startswith(f"http://indigothread.{BASE}/sources/google/finish?")
