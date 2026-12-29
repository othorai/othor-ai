# SPDX-License-Identifier: Apache-2.0
"""Google sign-in for Sheets through one redirect URI (M11b). Google allows no wildcard redirect
URIs, so every company's sign-in comes back to the root host; the signed `state` says which
company it was, and the root host hands the owner back to that company's host to finish."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from othor.connectors.sheets.oauth import Tokens
from tests.web.conftest import ROOT, Env, signup
from tests.web.test_sources_web import _to_sources

CALLBACK = f"{ROOT}/sources/google/callback"


@pytest.fixture
def google(env: Env, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Real mode, with Google's token endpoint and account lookup stubbed. Returns the
    redirect_uri each code exchange used."""
    import datetime as dt

    from othor.connectors.sheets import client as sheets_client
    from othor.connectors.sheets import oauth

    settings = env.app.state.services.settings  # type: ignore[attr-defined]
    settings.sheets_mode = "google"
    settings.google_client_id = "cid.apps.googleusercontent.com"
    used: list[str] = []

    def exchange(_s: Any, code: str, redirect_uri: str, http: Any = None) -> Tokens:
        used.append(redirect_uri)
        return Tokens("at-" + code, "rt", dt.datetime(2026, 11, 1, tzinfo=dt.UTC))

    monkeypatch.setattr(oauth, "exchange", exchange)
    monkeypatch.setattr(
        sheets_client.GoogleSheetsClient, "account", lambda self: "uday@indigothread.example"
    )
    return used


def _start(env: Env, host: str) -> dict[str, list[str]]:
    tok = env.csrf(f"{host}/setup/sources/sheets")
    r = env.client.post(
        f"{host}/sources/google/start",
        data={"csrf": tok, "setup": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith("https://accounts.google.com/")
    return parse_qs(urlparse(r.headers["location"]).query)


def _state(env: Env, data: dict[str, str]) -> str:
    svc = env.app.state.services  # type: ignore[attr-defined]
    return str(svc.signer("google-oauth").dumps(data, svc.clock()))


def test_the_redirect_uri_is_the_root_host_whatever_host_started(env: Env, google) -> None:
    _to_sources(env)
    q = _start(env, env.host("indigothread"))
    assert q["redirect_uri"] == [CALLBACK]


def test_the_root_callback_hands_back_to_the_company_host_and_finishes(env: Env, google) -> None:
    _to_sources(env)
    h = env.host("indigothread")
    state = _start(env, h)["state"][0]
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    assert r.status_code == 303
    to = urlparse(r.headers["location"])
    assert f"{to.scheme}://{to.netloc}" == h and to.path == "/sources/google/finish"
    r = env.client.get(r.headers["location"], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/setup/sources/sheets?sid=")
    # the code is exchanged against the same redirect URI Google was given
    assert google == [CALLBACK]


def test_a_tampered_or_stale_state_goes_nowhere(env: Env, google) -> None:
    _to_sources(env)
    good = _start(env, env.host("indigothread"))["state"][0]
    for state in (good[:-2] + "xx", "", "nonsense"):
        r = env.client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
        assert r.status_code == 404 and "location" not in r.headers
    assert google == []


def test_one_companys_state_cant_finish_on_another(env: Env, google) -> None:
    signup(env, email="meera@tanvi-foods.example", company="Tanvi Foods", slug="tanvi")
    env.client.cookies.clear()
    _to_sources(env)  # signed in to indigothread
    h = env.host("indigothread")
    other = _state(env, {"c": "00000000-0000-0000-0000-000000000001", "s": "tanvi"})
    r = env.client.get(f"{h}/sources/google/finish", params={"code": "c", "state": other})
    assert google == []
    # and the root host sends it to the company the state names, not the one asking
    r = env.client.get(CALLBACK, params={"code": "c", "state": other}, follow_redirects=False)
    assert urlparse(r.headers["location"]).netloc.startswith("tanvi.")
    assert google == []


def test_a_callback_on_a_company_host_is_not_found(env: Env, google) -> None:
    """Only the root host is registered at Google; the company-host path isn't a way in."""
    _to_sources(env)
    h = env.host("indigothread")
    state = _start(env, h)["state"][0]
    r = env.client.get(
        f"{h}/sources/google/callback", params={"code": "c", "state": state}, follow_redirects=False
    )
    assert r.status_code == 404 and google == []


def test_both_sheets_pages_load_the_real_picker(env: Env, google) -> None:
    """11 Nov 2026: on production the Picker did nothing in setup (the page's policy blocked
    Google's script) and the Sources page's panel was fixture-only. Both now load it."""
    from othor.web.middleware import SCRIPT_HOSTS

    _to_sources(env)
    h = env.host("indigothread")
    state = _start(env, h)["state"][0]
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    setup_url = env.client.get(r.headers["location"], follow_redirects=False).headers["location"]
    sid = parse_qs(urlparse(setup_url).query)["sid"][0]
    for url in (f"{h}{setup_url}", f"{h}/sources?panel=sheets&s={sid}"):
        page = env.client.get(url)
        assert page.status_code == 200, url
        assert "https://apis.google.com/js/api.js" in page.text, url
        assert "data-picker" in page.text and 'id="picked-files"' in page.text, url
        assert SCRIPT_HOSTS in page.headers["content-security-policy"], url


def _old_state(env: Env, data: dict[str, str], minutes: int) -> str:
    import datetime as dt

    svc = env.app.state.services  # type: ignore[attr-defined]
    then = svc.clock() - dt.timedelta(minutes=minutes)
    return str(svc.signer("google-oauth").dumps(data, then))


def _company_id(env: Env, slug: str) -> str:
    import sqlalchemy as sa

    from othor.core.models import Company

    with env.app.state.services.sf() as s:  # type: ignore[attr-defined]
        return str(s.scalars(sa.select(Company.id).where(Company.slug == slug)).one())


def test_a_slow_sign_in_within_30_minutes_still_finishes(env: Env, google) -> None:
    """#195: the owner took 21 minutes in Google's account chooser and got a 404."""
    _to_sources(env)
    cid = _company_id(env, "indigothread")
    state = _old_state(env, {"c": cid, "s": "indigothread", "setup": "1"}, minutes=21)
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    assert r.status_code == 303
    assert urlparse(r.headers["location"]).path == "/sources/google/finish"


@pytest.mark.parametrize(
    ("extra", "path", "query"),
    [
        ({"setup": "1"}, "/setup/sources/sheets", "google=late"),
        ({}, "/sources", "panel=sheets&google=late"),
    ],
)
def test_a_too_late_sign_in_goes_back_calmly_and_exchanges_nothing(
    env: Env, google, extra: dict[str, str], path: str, query: str
) -> None:
    _to_sources(env)
    h = env.host("indigothread")
    cid = _company_id(env, "indigothread")
    state = _old_state(env, {"c": cid, "s": "indigothread", **extra}, minutes=45)
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    assert r.status_code == 303
    to = urlparse(r.headers["location"])
    assert f"{to.scheme}://{to.netloc}" == h and to.path == path and to.query == query
    assert google == []  # the late code is never exchanged
    page = env.client.get(r.headers["location"])
    assert page.status_code == 200
    assert "Google sign-in took too long. Try again." in page.text
    assert "Sign in with Google" in page.text
    # and the expiry is the company's event
    import uuid

    import sqlalchemy as sa

    from othor.core.models import Event
    from othor.core.tenancy import tenant_scope

    with env.app.state.services.sf() as s, tenant_scope(uuid.UUID(cid)):  # type: ignore[attr-defined]
        acts = s.scalars(
            sa.select(Event.action).where(Event.action == "source.google_signin_expired")
        ).all()
    assert len(acts) == 1


def test_a_too_late_state_with_a_bad_signature_is_still_not_found(env: Env, google) -> None:
    _to_sources(env)
    cid = _company_id(env, "indigothread")
    state = _old_state(env, {"c": cid, "s": "indigothread"}, minutes=45)
    r = env.client.get(
        CALLBACK, params={"code": "c1", "state": state[:-2] + "xx"}, follow_redirects=False
    )
    assert r.status_code == 404 and "location" not in r.headers
    assert google == []


def test_an_empty_sheets_source_is_not_shown_as_scanning(env: Env, google) -> None:
    """#195: signed in, picker closed: the source said Scanning forever."""
    _to_sources(env)
    h = env.host("indigothread")
    state = _start(env, h)["state"][0]
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    env.client.get(r.headers["location"], follow_redirects=False)  # the source, no files yet
    page = env.client.get(f"{h}/sources")
    assert page.status_code == 200
    assert "No spreadsheets chosen" in page.text


def _google_source(env: Env) -> str:
    h = env.host("indigothread")
    state = _start(env, h)["state"][0]
    r = env.client.get(CALLBACK, params={"code": "c1", "state": state}, follow_redirects=False)
    setup_url = env.client.get(r.headers["location"], follow_redirects=False).headers["location"]
    return parse_qs(urlparse(setup_url).query)["sid"][0]


def _connected_by(env: Env, sid: str, value: str | None = None) -> str | None:
    import uuid

    from othor.connectors.models import Source
    from othor.core.tenancy import system_scope

    with env.app.state.services.sf() as s, system_scope("test: who connected it"):  # type: ignore[attr-defined]
        src = s.get(Source, uuid.UUID(sid))
        assert src is not None
        if value:
            src.connected_by = value
            s.commit()
        return src.connected_by


def test_only_the_person_who_signed_in_to_google_gets_its_token(env: Env, google, monkeypatch):
    """0.61.9: anyone signed in to the company could get a colleague's Google access token."""
    import uuid

    from othor.connectors import credentials
    from othor.connectors.sheets import access

    _to_sources(env)
    h = env.host("indigothread")
    sid = _google_source(env)
    monkeypatch.setattr(access, "client_for", lambda *a, **k: (None, None))
    tok = env.csrf(f"{h}/sources")
    url = f"{h}/sources/{sid}/picker-token"
    mine = env.client.post(url, data={"csrf": tok})
    assert mine.status_code == 200 and "at-c1" in mine.text

    _connected_by(env, sid, str(uuid.uuid4()))  # a colleague's sign-in
    loads: list[int] = []
    monkeypatch.setattr(credentials, "load", lambda *a, **k: loads.append(1) or {})
    r = env.client.post(url, data={"csrf": tok})
    assert r.status_code == 403 and "at-c1" not in r.text and "token" not in r.json()
    assert "connect Google Sheets with your own account" in r.json()["error"]
    assert r.headers["cache-control"] == "no-store" and not loads  # never even read


def test_reconnecting_makes_the_sign_in_that_persons(env: Env, google) -> None:
    import uuid

    _to_sources(env)
    h = env.host("indigothread")
    sid = _google_source(env)
    me = _connected_by(env, sid)
    _connected_by(env, sid, str(uuid.uuid4()))
    tok = env.csrf(f"{h}/sources")
    r = env.client.post(
        f"{h}/sources/google/start", data={"csrf": tok, "reconnect": sid}, follow_redirects=False
    )
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = env.client.get(CALLBACK, params={"code": "c2", "state": state}, follow_redirects=False)
    env.client.get(r.headers["location"], follow_redirects=False)
    assert _connected_by(env, sid) == me
