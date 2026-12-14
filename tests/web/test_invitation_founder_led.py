# SPDX-License-Identifier: Apache-2.0
"""Manually onboarded customers get no trial emails (owner, 13 Dec 2026): a company set up from
an `othor admin invite` invitation is founder-led, unless the invitation was made with
`--nurture`; on open sign-up (othor.ai) too, where the invitation link still marks the company.
A sign-up without an invitation is not founder-led."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from othor.core.config import Settings
from othor.core.models import Company, Event
from othor.core.tenancy import tenant_scope
from othor.mail.relay import MemoryRelay
from othor.migrations.runner import upgrade
from othor.web.app import create_app
from tests.needs import needs_site
from tests.web.conftest import BASE, ROOT, Clock, Env
from tests.web.test_invitations import _signup


def _env(tmp_path: Path, mode: str) -> Iterator[Env]:
    from othor.core import plugins

    url = f"sqlite:///{tmp_path / 'web.db'}"
    plugins.reset()
    plugins.load(Settings(_env_file=None, env="test"))  # type: ignore[call-arg]
    upgrade(url)
    relay, clock = MemoryRelay(), Clock()
    settings = Settings(
        _env_file=None,
        db_url=url,
        data_dir=str(tmp_path),
        env="test",  # type: ignore[arg-type]
        base_domain=BASE,
        mail_relay="memory",
        mail_from_domain="othor.localhost",
        public_site=True,
        signup=mode,  # type: ignore[arg-type]
        trial_days=14 if mode == "open" else 0,
    )
    app = create_app(settings, relay=relay, clock=clock)
    with TestClient(app, base_url=ROOT) as client:
        yield Env(client, relay, clock, app)


@pytest.fixture(params=["invite", "open"])
def fenv(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Env]:
    yield from _env(tmp_path, request.param)


def _company(e: Env) -> Company:
    with e.app.state.services.sf() as s:  # type: ignore[attr-defined]
        return s.scalars(sa.select(Company)).one()


@needs_site
def test_an_invited_company_is_founder_led(fenv: Env) -> None:
    _, code = fenv.app.state.services.auth.create_invitation("uday@example.com")  # type: ignore[attr-defined]
    r = _signup(fenv, code, "uday@example.com")
    assert r.status_code == 303
    c = _company(fenv)
    assert c.founder_led
    with fenv.app.state.services.sf() as s, tenant_scope(c.id):  # type: ignore[attr-defined]
        ev = s.scalars(sa.select(Event).where(Event.action == "company.founder_led")).one()
        assert ev.after["why"] == "invitation"


@needs_site
def test_with_nurture_the_trial_emails_apply(fenv: Env) -> None:
    _, code = fenv.app.state.services.auth.create_invitation("uday@example.com", nurture=True)  # type: ignore[attr-defined]
    assert _signup(fenv, code, "uday@example.com").status_code == 303
    assert not _company(fenv).founder_led


@needs_site
def test_open_sign_up_without_an_invitation_is_not_founder_led(tmp_path: Path) -> None:
    for e in _env(tmp_path, "open"):
        assert _signup(e, "", "asha@example.com").status_code == 303
        c = _company(e)
        assert not c.founder_led and c.trial_ends_at is not None


@needs_site
def test_open_sign_up_with_a_used_invitation_is_a_plain_sign_up(tmp_path: Path) -> None:
    for e in _env(tmp_path, "open"):
        _, code = e.app.state.services.auth.create_invitation("asha@example.com")  # type: ignore[attr-defined]
        e.app.state.services.auth.revoke_invitation(  # type: ignore[attr-defined]
            e.app.state.services.auth.invitations()[0].id  # type: ignore[attr-defined]
        )
        assert _signup(e, code, "asha@example.com").status_code == 303
        assert not _company(e).founder_led


def test_the_cli_flag() -> None:
    from typer.testing import CliRunner

    from othor.cli import app

    # CI's help is coloured and wrapped: read it plain and wide
    env = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"}
    out = CliRunner().invoke(app, ["admin", "invite", "--help"], env=env)
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out.output)
    assert "--nurture" in plain
