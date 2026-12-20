# SPDX-License-Identifier: Apache-2.0
"""Two-step sign-in (0.61, docs/plans/two-factor.md), end to end as the owner would: turn it on
in Account (a wrong code refused, the codes shown once), the sign-in asks for the app's code, a
recovery code works once, five wrong codes lock, the company switch forces set-up before any
page, Turn off is refused while it's required, and every action is in place and an event. The
People parts (a member can't change the switch, an admin's reset) are in
othor_ee/tests/test_two_step_people.py."""

from __future__ import annotations

import re
import uuid

import sqlalchemy as sa

from othor.core import two_step
from othor.core.models import AppUser
from tests.web.conftest import Env, signup

HX = {"HX-Request": "true"}
EMAIL = "uk@indigothread.example"


def _uid(env: Env, email: str = EMAIL) -> uuid.UUID:
    sf = env.app.state.services.sf  # type: ignore[attr-defined]
    with sf() as s:
        return s.scalars(sa.select(AppUser.id).where(AppUser.email == email)).one()


def _code(env: Env, uid: uuid.UUID, ahead: int = 0) -> str:
    secret = env.app.state.services.two_step.secret(uid)  # type: ignore[attr-defined]
    assert secret is not None
    return two_step.totp(secret, int(env.clock().timestamp()) // two_step.STEP + ahead)


def _digits(code: str) -> dict[str, str]:
    return {f"code{i}": d for i, d in enumerate(code)}


def _wrong(code: str) -> str:
    return "000000" if code != "000000" else "111111"


def _turn_on(env: Env, h: str) -> list[str]:
    c = env.client
    tok = env.csrf(h + "/account")
    r = c.post(h + "/account/two-step/start", data={"csrf": tok}, headers=HX)
    assert r.status_code == 200 and 'id="two-step"' in r.text and "<svg" in r.text
    assert "Scan with an authenticator app (Google Authenticator" in r.text
    uid = _uid(env)
    r = c.post(
        h + "/account/two-step/confirm",
        data={"csrf": tok, **_digits(_wrong(_code(env, uid)))},
        headers=HX,
    )
    assert r.status_code == 200 and "Wrong code. 4 attempts left." in r.text  # htmx swaps 2xx only
    assert "<svg" in r.text  # still on the same step, in place
    r = c.post(
        h + "/account/two-step/confirm", data={"csrf": tok, **_digits(_code(env, uid))}, headers=HX
    )
    assert r.status_code == 200 and "Each works once if you lose your phone." in r.text
    codes = re.findall(r"<li>([a-z0-9]{5}-[a-z0-9]{5})</li>", r.text)
    assert len(codes) == 10 and "Download" in r.text and "Copy" in r.text
    assert "no-store" in r.headers.get("cache-control", "")
    # shown once: the section afterwards names none of them
    after = c.get(h + "/account/two-step", headers=HX).text
    assert "On since" in after and "10 recovery codes left" in after
    assert not any(x in after for x in codes)
    assert not any(x in c.get(h + "/account").text for x in codes)
    return codes


def _sign_out_and_email_code(env: Env, h: str) -> object:
    c = env.client
    tok = env.csrf(h + "/account")
    c.post(h + "/logout", data={"csrf": tok})
    tok = env.csrf(h + "/login")
    c.post(h + "/login", data={"csrf": tok, "email": EMAIL})
    code = env.last_code(EMAIL)
    return c.post(h + "/login/code", data={"csrf": tok, **_digits(code)}, follow_redirects=False)


def test_turn_on_then_sign_in_asks_for_the_app_code(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    _turn_on(env, h)
    assert env.events("auth.two_step_on")
    env.clock.tick(seconds=60)
    r = _sign_out_and_email_code(env, h)
    assert r.status_code == 303 and r.headers["location"] == "/login/two-step"  # type: ignore[attr-defined]
    c = env.client
    assert (
        c.get(h + "/home", follow_redirects=False).headers["location"] == "/login"
    )  # no session yet
    page = c.get(h + "/login/two-step")
    assert "Enter the code from your authenticator app" in page.text
    assert "Use a recovery code instead" in page.text
    tok = env.csrf(h + "/login/two-step")
    r = c.post(
        h + "/login/two-step",
        data={"csrf": tok, **_digits(_code(env, _uid(env)))},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/setup/upload"
    assert c.get(h + "/setup/upload").status_code == 200
    last = env.events("auth.signed_in")[-1]
    assert (last.after or {}).get("two_step") == "app"


def test_the_same_code_twice_and_five_wrong_lock(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    _turn_on(env, h)
    env.clock.tick(seconds=60)
    _sign_out_and_email_code(env, h)
    c = env.client
    tok = env.csrf(h + "/login/two-step")
    good = _code(env, _uid(env))
    for left in (4, 3, 2, 1):
        r = c.post(h + "/login/two-step", data={"csrf": tok, **_digits(_wrong(good))})
        assert r.status_code == 400 and f"Wrong code. {left} attempt" in r.text
    r = c.post(h + "/login/two-step", data={"csrf": tok, **_digits(_wrong(good))})
    assert r.status_code == 429 and "Too many attempts. Try again in 15 minutes." in r.text
    r = c.post(h + "/login/two-step", data={"csrf": tok, **_digits(good)})
    assert r.status_code == 429  # locked: even the right code waits
    assert env.events("auth.two_step_failed") and env.events("auth.two_step_locked")


def test_a_recovery_code_works_once_and_switches_in_place(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    codes = _turn_on(env, h)
    env.clock.tick(seconds=60)
    _sign_out_and_email_code(env, h)
    c = env.client
    part = c.get(h + "/login/two-step?recovery=1", headers=HX)
    assert part.status_code == 200 and part.text.lstrip().startswith('<div class="auth-card"')
    assert "Enter a recovery code" in part.text and "<html" not in part.text
    tok = env.csrf(h + "/login/two-step")
    r = c.post(
        h + "/login/two-step/recovery",
        data={"csrf": tok, "recovery": codes[0].upper()},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == "/setup/upload"
    used = env.events("auth.recovery_used")
    assert used and (used[-1].after or {}).get("codes_left") == 9
    assert codes[0] not in str([e.after for e in env.events()])  # never in an event
    # the same code again, next time: refused
    env.clock.tick(seconds=60)
    _sign_out_and_email_code(env, h)
    tok = env.csrf(h + "/login/two-step")
    r = c.post(h + "/login/two-step/recovery", data={"csrf": tok, "recovery": codes[0]})
    assert r.status_code == 400 and "That code doesn’t work. 4 attempts left." in r.text


def test_the_company_switch_forces_set_up_and_holds_turn_off(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    c = env.client
    sec = c.get(h + "/settings?tab=security").text
    assert "Everyone signs in with two steps" in sec
    tok = env.csrf(h + "/settings")
    r = c.post(h + "/settings/two-step", data={"csrf": tok, "value": "on"}, headers=HX)
    assert r.status_code == 200 and 'id="security"' in r.text and "checked" in r.text
    ev = env.events("settings.require_two_step")
    assert ev and ev[-1].after == {"require_two_step": True}
    # the next sign-in sets it up before any page
    r = _sign_out_and_email_code(env, h)
    assert r.headers["location"] == "/login/two-step"  # type: ignore[attr-defined]
    page = c.get(h + "/login/two-step")
    assert (
        "Set up two-step sign-in" in page.text
        and "asks everyone to sign in with two steps" in page.text
    )
    assert "<svg" in page.text
    assert c.get(h + "/home", follow_redirects=False).headers["location"] == "/login"
    tok = env.csrf(h + "/login/two-step")
    r = c.post(h + "/login/two-step/setup", data={"csrf": tok, **_digits(_code(env, _uid(env)))})
    assert r.status_code == 200 and "Save your recovery codes" in r.text and "Continue" in r.text
    assert len(re.findall(r"<li>[a-z0-9]{5}-[a-z0-9]{5}</li>", r.text)) == 10
    assert c.get(h + "/setup/upload").status_code == 200  # signed in
    # Turn off is refused while the company requires it, and not offered
    acct = c.get(h + "/account").text
    assert "Indigo Thread Co. asks everyone to sign in with two steps." in acct
    assert "/account/two-step/off" not in acct
    env.clock.tick(seconds=60)
    tok = env.csrf(h + "/account")
    r = c.post(
        h + "/account/two-step/off",
        data={"csrf": tok, **_digits(_code(env, _uid(env)))},
        headers=HX,
    )
    assert r.status_code == 400 and "so it stays on" in r.text
    assert env.app.state.services.two_step.is_on(_uid(env))  # type: ignore[attr-defined]


def test_turn_off_needs_a_fresh_code(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    _turn_on(env, h)
    c = env.client
    ask = c.get(h + "/account/two-step/off", headers=HX)
    assert "To turn it off, enter the code from your authenticator app" in ask.text
    env.clock.tick(seconds=60)
    tok = env.csrf(h + "/account")
    uid = _uid(env)
    r = c.post(
        h + "/account/two-step/off",
        data={"csrf": tok, **_digits(_wrong(_code(env, uid)))},
        headers=HX,
    )
    assert r.status_code == 200 and "Wrong code." in r.text
    r = c.post(
        h + "/account/two-step/off", data={"csrf": tok, **_digits(_code(env, uid))}, headers=HX
    )
    assert r.status_code == 200 and "Two-step sign-in is off." in r.text and "Turn on" in r.text
    assert env.events("auth.two_step_off")
    # and the next sign-in is the email code alone
    r = _sign_out_and_email_code(env, h)
    assert r.headers["location"] == "/setup/upload"  # type: ignore[attr-defined]


def test_without_two_step_the_sign_in_is_unchanged(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    acct = env.client.get(h + "/account").text
    assert "Two-step sign-in" in acct and "Turn on" in acct
    r = _sign_out_and_email_code(env, h)
    assert r.headers["location"] == "/setup/upload"  # type: ignore[attr-defined]
    assert (
        env.client.get(h + "/login/two-step", follow_redirects=False).headers["location"]
        == "/login"
    )
