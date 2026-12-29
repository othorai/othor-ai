# SPDX-License-Identifier: Apache-2.0
"""0.61.17: one emailed code makes one company. A sign-up already finished, sent again, goes back
to the start and makes nothing."""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

from othor.core.models import Company
from tests.web.conftest import ROOT, Env, signup

COOKIE = "othor_signup"


def _slugs(env: Env) -> list[str]:
    with env.app.state.services.sf() as s:  # type: ignore[attr-defined]
        return sorted(s.scalars(sa.select(Company.slug)))


def _address(env: Env, slug: str) -> object:
    return env.client.post(
        f"{ROOT}/signup/address",
        data={"csrf": env.csrf(f"{ROOT}/signup"), "slug": slug, "tz": "Asia/Kolkata"},
        follow_redirects=False,
    )


def _finished_cookie(env: Env) -> str:
    """Sign up; the sign-up cookie as it stood on the last step."""
    kept: list[str] = []
    real = env.client.post

    def post(url: str, **kw: object) -> object:
        if url.endswith("/signup/address"):
            kept.append(str(env.client.cookies.get(COOKIE)))
        return real(url, **kw)  # type: ignore[arg-type]

    env.client.post = post  # type: ignore[method-assign,assignment]
    try:
        signup(env)
    finally:
        env.client.post = real  # type: ignore[method-assign]
    return kept[0]


def test_a_finished_sign_up_makes_no_second_company(env: Env) -> None:
    cookie = _finished_cookie(env)
    assert _slugs(env) == ["indigothread"]
    env.client.cookies.set(COOKIE, cookie, domain=ROOT.split("//")[1])
    r = _address(env, "second")
    assert r.status_code == 303 and r.headers["location"] == "/signup"  # type: ignore[attr-defined]
    assert _slugs(env) == ["indigothread"]


def test_a_new_code_makes_another_company(env: Env) -> None:
    """The same person may still start a second company: a new code, a new sign-up."""
    signup(env)
    env.clock.tick(minutes=5)
    signup(env, company="Kaveri Mills", slug="kaveri")
    assert _slugs(env) == ["indigothread", "kaveri"]


def test_a_refused_address_can_be_corrected(env: Env) -> None:
    """A company address that is taken spends nothing: the next try goes through."""
    signup(env)
    env.clock.tick(minutes=5)
    c = env.client
    tok = env.csrf(f"{ROOT}/signup")
    c.post(f"{ROOT}/signup", data={"csrf": tok, "name": "Asha", "email": "asha@kaveri.example"})
    code = env.last_code("asha@kaveri.example")
    c.post(f"{ROOT}/signup/verify", data={"csrf": tok, "code": code}, follow_redirects=False)
    c.post(f"{ROOT}/signup/choose", data={"csrf": tok, "company": "Kaveri"}, follow_redirects=False)
    assert _address(env, "indigothread").status_code == 400  # type: ignore[attr-defined]
    assert _address(env, "kaveri").status_code == 303  # type: ignore[attr-defined]
    assert _slugs(env) == ["indigothread", "kaveri"]


def test_the_wait_between_steps_still_ends_after_a_day(env: Env) -> None:
    svc = env.app.state.services  # type: ignore[attr-defined]
    data = {"email": "a@b.example", "name": "A", "verified": True, "company": "A"}
    old = {**data, "once": "x", "once_at": (env.clock() - dt.timedelta(days=2)).isoformat()}
    env.client.cookies.set(
        COOKIE, svc.signer("signup").dumps(old, svc.clock()), domain=ROOT.split("//")[1]
    )
    r = _address(env, "late")
    assert r.status_code == 303 and r.headers["location"] == "/signup"  # type: ignore[attr-defined]
    assert _slugs(env) == []
