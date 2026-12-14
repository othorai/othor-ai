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


def test_a_form_sent_back_at_once_sends_nothing(env: Env) -> None:
    sent = len(env.relay.outbox)
    r = _post(env, t=str(_shown(env)))
    assert r.status_code == 303  # type: ignore[attr-defined]
    assert len(env.relay.outbox) == sent
    r = _post(env, t=str(_shown(env) - 4))
    assert len(env.relay.outbox) == sent + 1
