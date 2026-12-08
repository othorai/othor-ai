# SPDX-License-Identifier: LicenseRef-Othor-Enterprise
"""Previews of Members 2.0 (0.49) for the owner's check against the v2 boards. Dev only:

    PYTEST_XDIST_WORKER=m2only .venv/bin/python -m pytest tests/ui/preview_members_2.py -s \
        -p no:cacheprovider -o addopts=""

The sample's night of 1 Nov with every enterprise feature, Rohit Mehra a North-only Sales member.
1280 wide, as the super admin and as Rohit, into ~/Desktop/othor-preview/members-2-built/."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("othor_ee")

from othor.core.tenancy import tenant_scope
from tests.ui.test_capture_states import serve
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401

_world = pytest.importorskip("othor_ee.tests.members_world")
member_brief, member_night = _world.member_brief, _world.member_night

OUT = Path(
    os.environ.get("OTHOR_PREVIEW_OUT")  # a dated folder for a reshoot
    or Path.home() / "Desktop" / "othor-preview" / "members-2-built"
)
ROOT = Path(__file__).resolve().parents[2]
W = 1280


def _ctx(b: Any, token: str) -> Any:
    ctx = b.new_context(viewport={"width": W, "height": 900}, device_scale_factor=2)
    ctx.add_cookies(
        [{"name": "othor_session", "value": token, "domain": f"indigothread.{BASE}", "path": "/"}]
    )
    return ctx


def _shot(pg: Any, name: str, full: bool = True) -> None:
    pg.wait_for_timeout(350)
    pg.screenshot(path=str(OUT / f"{name}.png"), full_page=full)


def test_preview_members_2(
    tmp_path: Any,
    tmp_path_factory: Any,
    sample: Any,  # noqa: F811
    need_sources: Any,  # noqa: F811
) -> None:
    from playwright.sync_api import sync_playwright

    from othor.chat import from_member

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with member_night(tmp_path, tmp_path_factory, sample) as (env, _h, cid, _rid, svc, _mc, uid):
        member_brief(svc, cid, uid)
        with svc.sf() as s, tenant_scope(cid):  # a suggestion Rohit sent (board e)
            from othor.ontology import service

            from_member.send(
                s,
                {
                    "kind": "business_fact",
                    "title": "North dealers order through the Delhi depot",
                    "lead": "Rohit says North’s dealers order through Delhi.",
                    "changes": [
                        {
                            "type": "business_fact",
                            "key": "north_dealers",
                            "body": {"text": "North dealers order through Delhi", "kind": "other"},
                        }
                    ],
                    "ok": True,
                    "version": service.current_number(s),
                },
                user_id=uid,
                name="Rohit Mehra",
                message_id="preview",
            )
            s.commit()
        admin = [c.value for c in env.client.cookies.jar if c.name == "othor_session"][-1]
        rohit = svc.auth.create_session(uid, cid, "preview")
        with serve(env.app) as port, sync_playwright() as pw:
            app = f"http://indigothread.{BASE}:{port}"
            b = pw.chromium.launch()
            ctx = _ctx(b, admin)
            pg = ctx.new_page()
            pg.goto(app + "/home", wait_until="networkidle")
            _shot(pg, "01-admin-home-dark-band", full=False)
            pg.goto(app + "/people", wait_until="networkidle")
            _shot(pg, "02-people")
            pg.fill('input[name="line"]', "Anil Kumar, Sales head East")
            pg.click('form.person-line button[type="submit"]')
            pg.wait_for_selector(".pdraft")
            _shot(pg, "03-people-draft-no-email-a2")
            pg.fill(
                'input[name="line"]', "Anil Kumar, Sales head East, anil.kumar@indigothread.example"
            )
            pg.click('form.person-line button[type="submit"]')
            pg.wait_for_selector('.pdraft input[name="email"][value*="anil"]')
            _shot(pg, "04-people-invite-draft-a")
            pg.click(".pdraft-acts button.primary")
            pg.wait_for_selector(".toast")
            _shot(pg, "05-people-invited-b")
            pg.goto(app + "/people?tab=coverage", wait_until="networkidle")
            _shot(pg, "06-who-covers-what-g")
            pg.goto(app + "/ontology?tab=review", wait_until="networkidle")
            _shot(pg, "07-to-review-from-rohit-e", full=False)
            # the Member | Admin switch, on Admin from the line (owner, 4 Dec 2026)
            pg.goto(app + "/people", wait_until="networkidle")
            pg.fill('input[name="line"]', "Leela Tandon, admin, leela.tandon@indigothread.example")
            pg.click('form.person-line button[type="submit"]')
            pg.wait_for_selector('.pdraft input[name="role"][value="admin"][checked]')
            _shot(pg, "09-people-draft-admin")
            pg.goto(app + "/people", wait_until="networkidle")
            pg.click(f'#person-{uid} form[hx-post$="/view-as"] button')
            pg.wait_for_url("**/home")
            pg.wait_for_load_state("networkidle")
            _shot(pg, "08-view-as-rohit-home-c")
            ctx.close()
            ctx = _ctx(b, rohit)
            pg = ctx.new_page()
            for name, path in (
                ("10-member-home", "/home"),
                ("11-member-outside-d", "/look-back"),
                ("12-member-sweep", "/sweep"),
                ("13-member-briefs", "/brief"),
                ("14-member-business-model", "/ontology"),
                ("15-member-action-plan", "/action-plan"),
                ("16-member-forecasts", "/forecasts"),
            ):
                pg.goto(app + path, wait_until="networkidle")
                _shot(pg, name)
            ctx.close()
            b.close()
