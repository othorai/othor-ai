# SPDX-License-Identifier: Apache-2.0
"""0.57 · the founder's emails to a trial (othor.nurture), end to end on the SQLite app: the
worker's tick sends at most one a day to the person who signed up (not every member), each once,
logged as an event; the footer's stop link stops them; nothing sends before the cut-over, without
a sender, or to a founder-led trial; `othor admin nurture` stops, holds, replaces the
do-not-contact list and lists what falls due, each with an event."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from typer.testing import CliRunner

from othor import nurture
from othor.core.models import AppUser, Company, Membership, NurtureBlock, PlatformEvent
from othor.core.tenancy import system_scope, tenant_scope
from tests.web.conftest import ROOT, Env, make_env, signup

START = dt.datetime(2026, 11, 4, 9, 0, tzinfo=dt.UTC)  # the test clock: 14:30 IST
TRIAL: dict[str, Any] = {
    "signup": "open",
    "trial_days": 14,
    "support_email": "support@othor.ai",
    "nurture_from": "founder@indigothread.example",
    "nurture_from_name": "Asha Varma",
    "nurture_reply_to": "founder+replies@indigothread.example",
    "nurture_bcc": "founder+sent@indigothread.example",
    "nurture_since": START - dt.timedelta(days=1),
}


def _set(env: Env, **company: Any) -> None:
    svc = env.app.state.services
    with svc.sf() as s, system_scope("test"):
        c = s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()
        for k, v in company.items():
            setattr(c, k, v)
        s.commit()


def _company(env: Env) -> Company:
    svc = env.app.state.services
    with svc.sf() as s, system_scope("test"):
        return s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()


def _tick(env: Env) -> int:
    svc = env.app.state.services
    return nurture.tick(svc.sf, svc.settings, env.relay, svc.key, env.clock())


def _sent(env: Env) -> list:
    return [m for m in env.relay.outbox if "/emails/stop" in m.text]


def _trial(env: Env, ago: dt.timedelta = dt.timedelta(hours=2)) -> None:
    """Signed up `ago` (the app stamps created_at with the real clock; the test's is fixed)."""
    signup(env)
    _set(env, created_at=env.clock() - ago)


def _member(env: Env, email: str) -> None:
    """A second person at the company: they never get these emails."""
    svc = env.app.state.services
    c = _company(env)
    with svc.sf() as s, system_scope("test"):
        u = AppUser(email=email, name="Priya Rao")
        s.add(u)
        s.flush()
        with tenant_scope(c.id):
            s.add(Membership(company_id=c.id, workspace_id=c.id, user_id=u.id, role="admin"))
        s.commit()


def test_first_email_to_the_signer_up_once_then_one_a_day_then_stop(tmp_path: Path) -> None:
    with make_env(tmp_path, **TRIAL) as env:
        _trial(env, ago=dt.timedelta(minutes=30))
        _member(env, "priya@indigothread.example")
        assert _tick(env) == 0  # too soon after sign-up
        _set(env, created_at=env.clock() - dt.timedelta(hours=2))
        assert _tick(env) == 1
        (m,) = _sent(env)
        assert m.to == "uk@indigothread.example" and m.subject == "Quick question"
        assert m.text.startswith("Hi Uday,\n\nI'm Unni. I built Othor AI")
        assert (
            m.sender == "Asha Varma <founder@indigothread.example>"
            and m.reply_to == "founder+replies@indigothread.example"
        )
        assert (
            m.bcc == "founder+sent@indigothread.example"
            and m.stream == "broadcast"
            and '">unsubscribe</a>' in m.html  # the HTML twin's stop link sits on words (14 Dec)
        )
        assert _tick(env) == 0  # once, and one a day
        ev = env.events("mail.nurture.1")
        assert len(ev) == 1 and ev[0].object_id == str(_company(env).id)

        env.clock.tick(hours=20)  # 20 hours after email 1
        assert _tick(env) == 0
        env.clock.tick(hours=4)  # day 1: nothing due
        assert _tick(env) == 0
        env.clock.tick(days=1)  # day 2
        assert _tick(env) == 1
        assert _sent(env)[-1].subject == "The numbers worth watching first"
        assert {x.to for x in _sent(env)} == {"uk@indigothread.example"}

        # the footer's stop link: a page on the root host, and no more
        url = re.search(r"or unsubscribe: (\S+)", _sent(env)[-1].text).group(1)
        path = "/emails/" + url.split("/emails/", 1)[1]
        r = env.client.get(ROOT + path)
        assert r.status_code == 200 and "Emails stopped" in r.text
        assert "Indigo Thread Co." in r.text
        assert _company(env).nurture_stopped_at is not None
        assert env.client.get(ROOT + path).status_code == 200
        assert len(env.events("nurture.stopped")) == 1
        env.clock.tick(days=10)
        assert _tick(env) == 0


def test_a_forged_or_old_stop_link_does_nothing(tmp_path: Path) -> None:
    with make_env(tmp_path, **TRIAL) as env:
        _trial(env)
        svc = env.app.state.services
        good = nurture.stop_url(svc.settings, svc.key, _company(env).id, env.clock())
        good = good.split("?t=")[1]
        assert env.client.get(ROOT + "/emails/stop?t=forged.token").status_code == 404
        assert env.client.get(ROOT + "/emails/stop?t=" + good[:-2] + "xx").status_code == 404
        env.clock.tick(days=121)
        assert env.client.get(ROOT + "/emails/stop?t=" + good).status_code == 404
        assert _company(env).nurture_stopped_at is None


def test_one_click_from_the_mail_client(tmp_path: Path) -> None:
    with make_env(tmp_path, **TRIAL) as env:
        _trial(env)
        svc = env.app.state.services
        url = nurture.stop_url(svc.settings, svc.key, _company(env).id, env.clock())
        r = env.client.post(ROOT + "/emails/stop?t=" + url.split("?t=")[1])
        assert r.status_code == 200 and _company(env).nurture_stopped_at is not None


def test_nothing_before_the_cut_over_or_without_a_sender(tmp_path: Path) -> None:
    for name, over in (
        ("before", {"nurture_since": START + dt.timedelta(days=1)}),  # created before it
        ("blank-since", {"nurture_since": None}),
        ("blank-from", {"nurture_from": ""}),
        ("no-trial", {"trial_days": 0}),
    ):
        (tmp_path / name).mkdir()
        with make_env(tmp_path / name, **{**TRIAL, **over}) as env:
            _trial(env)
            assert _tick(env) == 0 and not _sent(env), name


def test_quiet_around_the_brief_time(tmp_path: Path) -> None:
    with make_env(tmp_path, **TRIAL) as env:
        _trial(env)
        _set(env, brief_time="15:00")  # 14:30 IST now
        assert _tick(env) == 0
        _set(env, brief_time="06:00")
        assert _tick(env) == 1


def test_after_the_close(tmp_path: Path) -> None:
    from othor import trials

    with make_env(tmp_path, **TRIAL) as env:
        _trial(env)
        svc = env.app.state.services
        env.clock.tick(days=14)
        trials.tick(svc.sf, svc.settings, env.relay, svc.auth, env.clock())
        assert _company(env).deleted_at is not None
        env.clock.tick(days=1)
        assert _tick(env) == 0  # a day after the end
        env.clock.tick(days=1, hours=1)
        assert _tick(env) == 1
        last = _sent(env)[-1]
        assert (
            last.subject == "One question about your trial"
            and "Your trial's data stays until " in last.text
        )


@contextmanager
def _cli(env: Env, monkeypatch) -> Iterator[CliRunner]:
    from othor import cli
    from othor.core import config

    svc = env.app.state.services
    monkeypatch.setenv("OTHOR_DB_URL", svc.settings.db_url.get_secret_value())
    monkeypatch.setenv("OTHOR_DATA_DIR", str(svc.settings.data_dir))
    monkeypatch.setattr(cli, "_admin_now", lambda: env.clock())
    for k in ("signup", "trial_days", "nurture_from", "nurture_since"):
        monkeypatch.setenv(f"OTHOR_{k.upper()}", str(TRIAL[k]))
    config.get_settings.cache_clear()
    try:
        yield CliRunner()
    finally:
        config.get_settings.cache_clear()


def _platform(env: Env, action: str) -> list[PlatformEvent]:
    with env.app.state.services.sf() as s:
        return list(s.scalars(sa.select(PlatformEvent).where(PlatformEvent.action == action)))


def test_founder_led_from_the_cli_gets_nothing(tmp_path: Path, monkeypatch) -> None:
    from othor import cli

    with make_env(tmp_path, **TRIAL) as env, _cli(env, monkeypatch) as run:
        _trial(env)
        assert run.invoke(cli.app, ["admin", "trial", "indigothread", "--off"]).exit_code == 2
        ok = run.invoke(cli.app, ["admin", "trial", "indigothread", "--founder-led"])
        assert ok.exit_code == 0, ok.output
        assert _company(env).founder_led is True and _tick(env) == 0
        assert env.events("company.trial_changed")[-1].after == {"founder_led": True}
        off = run.invoke(cli.app, ["admin", "trial", "indigothread", "--founder-led", "--off"])
        assert off.exit_code == 0 and _tick(env) == 1
        shown = run.invoke(cli.app, ["admin", "companies"])
        assert shown.exit_code == 0 and "Last trial email" in shown.output, shown.output


def test_admin_nurture_stop_hold_dnc_and_due(tmp_path: Path, monkeypatch) -> None:
    from othor import cli

    with make_env(tmp_path, **TRIAL) as env, _cli(env, monkeypatch) as run:
        _trial(env)
        bad = run.invoke(cli.app, ["admin", "nurture"])
        assert bad.exit_code == 2

        due = run.invoke(cli.app, ["admin", "nurture", "--due", "2026-11-20"])
        assert due.exit_code == 0, due.output
        assert "indigothread" in due.output and "uk@indigothread.example" in due.output
        assert len(_platform(env, "nurture.due_listed")) == 1

        # held to the end of tomorrow: nothing until the day after
        held = run.invoke(
            cli.app,
            ["admin", "nurture", "--hold", "UK@indigothread.example", "--until", "2026-11-05"],
        )
        assert held.exit_code == 0, held.output
        assert _tick(env) == 0
        env.clock.tick(days=1)
        assert _tick(env) == 0
        env.clock.tick(days=1)  # 6 Nov, 09:00 UTC
        assert _tick(env) == 1
        assert len(_platform(env, "nurture.held")) == 1

        # stopped for good
        stop = ["admin", "nurture", "--stop", "uk@indigothread.example"]  # a reply, logged
        assert run.invoke(cli.app, stop).exit_code == 0
        env.clock.tick(days=1)
        assert _tick(env) == 0
        assert len(_platform(env, "nurture.person_stopped")) == 1
        with env.app.state.services.sf() as s:
            s.execute(sa.delete(NurtureBlock).where(NurtureBlock.kind == "stop"))
            s.commit()
        env.clock.tick(days=1)  # day 4: email 3
        assert _tick(env) == 1

        # the do-not-contact list, replaced whole
        f = tmp_path / "dnc.txt"
        f.write_text("someone@else.example\nUK@indigothread.example\n\n")
        ok = run.invoke(cli.app, ["admin", "nurture", "--dnc", str(f)])
        assert ok.exit_code == 0 and "2 addresses" in ok.output
        env.clock.tick(days=1)
        assert _tick(env) == 0
        f.write_text("someone@else.example\n")
        assert run.invoke(cli.app, ["admin", "nurture", "--dnc", str(f)]).exit_code == 0
        env.clock.tick(days=7)  # day 12: email 6
        assert _tick(env) == 1 and _sent(env)[-1].subject.startswith("Your trial ends on ")
        assert len(_platform(env, "nurture.dnc_replaced")) == 2


def test_admin_nurture_unhold_and_the_latest_hold_counts(tmp_path: Path, monkeypatch) -> None:
    """18 Dec 2026: a hold set in error could only be lifted by hand, and a later shorter hold
    didn't shorten an earlier longer one. The latest hold on an address counts; --unhold lifts
    every hold on it (a `nurture.hold_lifted` event), and a stop stays a stop."""
    from othor import cli

    with make_env(tmp_path, **TRIAL) as env, _cli(env, monkeypatch) as run:
        _trial(env)
        long = ["admin", "nurture", "--hold", "uk@indigothread.example", "--until", "2026-12-31"]
        short = ["admin", "nurture", "--hold", "uk@indigothread.example", "--until", "2026-11-03"]
        assert run.invoke(cli.app, long).exit_code == 0
        assert _tick(env) == 0
        assert run.invoke(cli.app, short).exit_code == 0  # ended yesterday: no longer held
        assert _tick(env) == 1

        assert run.invoke(cli.app, long).exit_code == 0
        env.clock.tick(days=1)
        assert _tick(env) == 0
        lifted = run.invoke(cli.app, ["admin", "nurture", "--unhold", "UK@indigothread.example"])
        assert lifted.exit_code == 0 and "holds lifted" in lifted.output, lifted.output
        from othor import nurture

        with env.app.state.services.sf() as s:
            assert not nurture.blocked(s, "uk@indigothread.example", env.clock())
        (ev,) = _platform(env, "nurture.hold_lifted")
        assert ev.object_id == "uk@indigothread.example" and ev.before == {
            "holds": 1
        }  # one hold an address: each replaced the last
        with env.app.state.services.sf() as s:
            assert not s.scalars(sa.select(NurtureBlock).where(NurtureBlock.kind == "hold")).all()

        none = run.invoke(cli.app, ["admin", "nurture", "--unhold", "nobody@else.example"])
        assert none.exit_code == 0 and "No hold" in none.output
        assert (
            run.invoke(
                cli.app, ["admin", "nurture", "--unhold", "x", "--until", "2026-11-09"]
            ).exit_code
            == 2
        )
