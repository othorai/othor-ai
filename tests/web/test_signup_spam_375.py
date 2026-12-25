# SPDX-License-Identifier: Apache-2.0
"""#375 (12 Dec 2026): the sign-up form can't relay spam. A bot types a spam line as a name and a
stranger's address as the email; the code email to that unconfirmed address names nothing the
visitor typed, names with emoji or over 80 characters are refused, and a filled honeypot or a
form sent back within 3 seconds stores nothing and sends nothing."""

from __future__ import annotations

import re

from tests.web.conftest import ROOT, Env

SPAM = "🚀100k TL bonusunu almak icin simdi giris yap 🚀"


def _shown(env: Env) -> int:
    r = env.client.get(f"{ROOT}/signup")
    m = re.search(r'name="t" value="(\d+)"', r.text)
    assert m, "the sign-up form carries when it was shown"
    return int(m.group(1))


def _post(env: Env, **data: str) -> object:
    tok = env.csrf(f"{ROOT}/signup")
    form = {"csrf": tok, "name": "A B", "email": "x@example.com", "company": "Plain Co", **data}
    return env.client.post(f"{ROOT}/signup", data=form, follow_redirects=False)


def test_the_code_email_to_an_unconfirmed_address_names_nothing_typed(env: Env) -> None:
    r = _post(env, company="Plain Typed Co", t=str(_shown(env) - 30))
    assert r.status_code == 303  # type: ignore[attr-defined]
    msg = env.relay.outbox[-1]
    assert msg.to == "x@example.com"
    assert "Plain Typed Co" not in msg.text and "Plain Typed Co" not in msg.html
    assert "A B" not in msg.text
    assert "Here is your Othor AI sign-up code:" in msg.text


def test_spam_names_and_companies_are_refused(env: Env) -> None:
    for field in ("name", "company"):
        sent = len(env.relay.outbox)
        r = _post(env, **{field: SPAM})
        assert r.status_code == 400, field  # type: ignore[attr-defined]
        assert "not emoji or symbols" in r.text  # type: ignore[attr-defined]
        r = _post(env, **{field: "x" * 81})
        assert r.status_code == 400 and "80 characters or fewer" in r.text  # type: ignore[attr-defined]
        assert len(env.relay.outbox) == sent


def test_a_filled_honeypot_sends_nothing(env: Env) -> None:
    sent = len(env.relay.outbox)
    r = _post(env, website="https://spam.example", t=str(_shown(env) - 30))
    assert r.status_code == 303  # type: ignore[attr-defined]  (looks sent to the bot)
    assert len(env.relay.outbox) == sent


def test_a_form_sent_back_at_once_is_asked_again_with_what_was_typed(env: Env) -> None:
    """0.60 (owner, 17 Dec 2026): a quick person isn't dropped in silence. The form comes back
    in place with what they typed and one line; its new time passes, so the next press goes."""
    sent = len(env.relay.outbox)
    r = _post(env, name="Asha Rao", email="asha@plain.example", t=str(_shown(env)))
    assert r.status_code == 200  # type: ignore[attr-defined]
    page = r.text  # type: ignore[attr-defined]
    assert "Please check your details and press Sign up again" in page  # the button's words
    for typed in ('value="Asha Rao"', 'value="asha@plain.example"'):
        assert typed in page, typed
    assert len(env.relay.outbox) == sent  # nothing sent yet
    t = re.search(r'name="t" value="(\d+)"', page)
    assert t
    r = _post(env, name="Asha Rao", email="asha@plain.example", t=t.group(1))
    assert r.status_code == 303 and r.headers["location"] == "/signup/verify"  # type: ignore[attr-defined]
    assert len(env.relay.outbox) == sent + 1 and env.relay.outbox[-1].to == "asha@plain.example"


def test_a_filled_honeypot_is_still_dropped_in_silence_even_when_quick(env: Env) -> None:
    sent = len(env.relay.outbox)
    r = _post(env, website="https://spam.example", t=str(_shown(env)))
    assert r.status_code == 303 and r.headers["location"] == "/signup/verify"  # type: ignore[attr-defined]
    assert len(env.relay.outbox) == sent


def test_head_answers_like_get(env: Env) -> None:
    """0.60: HEAD /signup (and any page) answers as GET does, with no body; a GET that does
    something once (a hand-off, a stop link) is left out."""
    for path in ("/signup", "/login", "/"):
        got, head = env.client.get(ROOT + path), env.client.head(ROOT + path)
        assert head.status_code == got.status_code == 200, path
        assert head.content == b"", path
    assert env.client.head(ROOT + "/emails/stop?t=x").status_code != 200


def test_a_temporary_address_is_refused_on_othor_ai_only(env: Env) -> None:
    """25 Dec 2026: a new address from a throwaway service was a new free trial. A subdomain is
    refused too; a self-hosted install refuses none."""
    svc = env.app.state.services
    was = svc.settings.edition
    try:
        svc.settings.edition = "hosted"
        for address in ("a@mailinator.com", "a@x.yopmail.com"):
            sent = len(env.relay.outbox)
            r = _post(env, email=address, t=str(_shown(env) - 30))
            assert r.status_code == 400, address  # type: ignore[attr-defined]
            assert "Please use your work email." in r.text  # type: ignore[attr-defined]
            assert len(env.relay.outbox) == sent
        r = _post(env, email="asha@gmail.com", t=str(_shown(env) - 30))
        assert r.status_code == 303  # type: ignore[attr-defined]
        svc.settings.edition = "ee"
        r = _post(env, email="a@mailinator.com", t=str(_shown(env) - 30))
        assert r.status_code == 303  # type: ignore[attr-defined]
    finally:
        svc.settings.edition = was
