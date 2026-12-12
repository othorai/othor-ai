# SPDX-License-Identifier: Apache-2.0
"""0.58 · the trial-started email: sent at sign-up to the person who signed up, once (an event),
from the app's usual sender on the default stream, with the trial's real dates; only on the
website's install with open sign-up and a trial; a relay that refuses it doesn't stop sign-up."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import sqlalchemy as sa

from othor import trials
from othor.core.models import Company, PlatformEvent
from othor.core.tenancy import system_scope
from tests.web.conftest import Env, make_env, signup

SITE = {
    "signup": "open",
    "trial_days": 14,
    "public_site": True,
    "support_email": "support@othor.ai",
}
SUBJECT = "[Othor AI] Your trial with Othor AI has started"


def _welcomes(env: Env) -> list:
    return [m for m in env.relay.outbox if m.subject == SUBJECT]


def _company(env: Env) -> Company:
    with env.app.state.services.sf() as s, system_scope("test"):
        return s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()


def _logged(env: Env, action: str = "mail.trial_started") -> list[PlatformEvent]:
    with env.app.state.services.sf() as s:
        q = sa.select(PlatformEvent).where(PlatformEvent.action == action)
        return list(s.scalars(q))


def test_sent_once_at_sign_up_with_the_trials_dates(tmp_path: Path) -> None:
    with make_env(tmp_path, **SITE) as env:
        signup(env)
        (m,) = _welcomes(env)
        assert m.to == "uk@indigothread.example"
        assert m.sender.startswith('"Indigo Thread Co. · Othor AI" <brief@')  # not the founder
        assert m.stream is None and m.bcc is None and m.html  # the transactional stream
        # the clock is 4 Nov 2026 09:00 UTC: ends 18 Nov, removed 30 days on (18 Dec)
        assert _company(env).trial_ends_at is not None
        assert "The 14-day free trial runs until 18 Nov 2026." in m.text
        assert "removed for good on 18 Dec 2026" in m.text
        assert "Sign in: https://indigothread.othor.localhost/login" in m.text
        assert "Questions? Write to support@othor.ai or use " in m.text
        assert len(_logged(env)) == 1
        svc = env.app.state.services
        assert not trials.welcome(
            svc.sf, svc.settings, env.relay, _company(env).id, m.to, env.clock()
        )
        assert len(_welcomes(env)) == 1  # never twice


def test_not_on_a_self_hosted_install_or_without_a_trial(tmp_path: Path) -> None:
    for name, over in (
        ("self-hosted", {"public_site": False}),
        ("no-trial", {"trial_days": 0}),
    ):
        (tmp_path / name).mkdir()
        with make_env(tmp_path / name, **{**SITE, **over}) as env:
            signup(env)
            assert not _welcomes(env) and not _logged(env), name


def test_a_relay_that_refuses_it_is_not_logged_and_sign_up_goes_on(tmp_path: Path) -> None:
    with make_env(tmp_path, **{**SITE, "public_site": False}) as env:
        signup(env)
        svc = env.app.state.services
        site = svc.settings.model_copy(update={"public_site": True})
        env.relay.fail = True
        cid = _company(env).id
        assert not trials.welcome(svc.sf, site, env.relay, cid, "a@b.example", env.clock())
        assert len(_logged(env, "mail.trial_not_sent")) == 1
        env.relay.fail = False
        assert trials.welcome(svc.sf, site, env.relay, cid, "a@b.example", env.clock())
        assert not trials.welcome(svc.sf, site, env.relay, cid, "a@b.example", env.clock())
        assert len(_logged(env)) == 2 and len(env.relay.outbox) >= 1


def test_without_a_support_address_it_still_reads(tmp_path: Path) -> None:
    with make_env(tmp_path, **{**SITE, "support_email": ""}) as env:
        signup(env)
        (m,) = _welcomes(env)
        assert "Questions? Ask whoever runs this Othor AI." in m.text


def test_a_failed_send_at_sign_up_is_retried_by_the_worker(tmp_path: Path) -> None:
    with make_env(tmp_path, **SITE) as env:
        svc = env.app.state.services
        real = env.relay.send

        def refuse(msg):  # type: ignore[no-untyped-def]
            if msg.subject == SUBJECT:
                from othor.mail.relay import MailSendError

                raise MailSendError("relay down")
            return real(msg)

        env.relay.send = refuse  # type: ignore[method-assign]
        signup(env)
        assert not _welcomes(env) and len(_logged(env)) == 1  # claimed, then freed
        assert len(_logged(env, "mail.trial_not_sent")) == 1
        env.relay.send = real  # type: ignore[method-assign]
        trials.tick(svc.sf, svc.settings, env.relay, svc.auth, env.clock())
        assert not _welcomes(env)  # no OTHOR_NURTURE_SINCE: no retry
        site = svc.settings.model_copy(update={"nurture_since": env.clock() - dt.timedelta(days=1)})
        _set_created(env, env.clock() - dt.timedelta(days=2))  # before it: no retry
        trials.tick(svc.sf, site, env.relay, svc.auth, env.clock())
        assert not _welcomes(env)
        _set_created(env, env.clock())
        trials.tick(svc.sf, site, env.relay, svc.auth, env.clock())
        (m,) = _welcomes(env)
        assert m.to == "uk@indigothread.example" and len(_logged(env)) == 2
        trials.tick(svc.sf, site, env.relay, svc.auth, env.clock())
        assert len(_welcomes(env)) == 1


def _set_created(env: Env, at) -> None:  # type: ignore[no-untyped-def]
    with env.app.state.services.sf() as s, system_scope("test"):
        c = s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()
        c.created_at = at
        s.commit()
