# SPDX-License-Identifier: LicenseRef-Othor-Enterprise
"""Previews of Members 3.0 (0.50, push B) for the owner's check against boards g–j. Dev only:

    PYTEST_XDIST_WORKER=m3only .venv/bin/python -m pytest tests/ui/preview_members_3.py -s \
        -p no:cacheprovider -o addopts=""

The sample's night of 1 Nov with every enterprise feature, Rohit Mehra a North-only Sales member,
then a second night so his parts are forecast. At 1280 and at phone width (390), as the super
admin (g, h) and as Rohit (i, j), into ~/Desktop/othor-preview/members-3-built/."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("othor_ee")

from tests.ui.test_capture_states import serve
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401

_world = pytest.importorskip("othor_ee.tests.members_world")
member_night = _world.member_night
run_again = pytest.importorskip("othor_ee.tests.discover_world").run_again

OUT = Path(
    os.environ.get("OTHOR_PREVIEW_OUT")
    or Path.home() / "Desktop" / "othor-preview" / "members-3-built"
)
ROOT = Path(__file__).resolve().parents[2]
WIDTHS = ((1280, "desk"), (390, "phone"))


def _ctx(b: Any, token: str, w: int) -> Any:
    ctx = b.new_context(
        viewport={"width": w, "height": 900 if w > 600 else 844},
        device_scale_factor=2,
        is_mobile=w < 600,
        has_touch=w < 600,
    )
    ctx.add_cookies(
        [{"name": "othor_session", "value": token, "domain": f"indigothread.{BASE}", "path": "/"}]
    )
    return ctx


def _shot(pg: Any, name: str) -> None:
    pg.evaluate("window.scrollTo(0, 0)")
    pg.wait_for_timeout(400)
    pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
    (OUT / f"{name}.txt").write_text(pg.inner_text("main") if pg.query_selector("main") else "")


def test_preview_members_3(
    tmp_path: Any,
    tmp_path_factory: Any,
    sample: Any,  # noqa: F811
    need_sources: Any,  # noqa: F811
) -> None:
    from playwright.sync_api import sync_playwright

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with member_night(tmp_path, tmp_path_factory, sample) as (env, _h, cid, _rid, svc, _mc, uid):
        run_again(env, cid)  # the first night after Rohit joined: his parts are forecast
        admin = [c.value for c in env.client.cookies.jar if c.name == "othor_session"][-1]
        rohit = svc.auth.create_session(uid, cid, "preview")
        with serve(env.app) as port, sync_playwright() as pw:
            app = f"http://indigothread.{BASE}:{port}"
            b = pw.chromium.launch()
            for w, tag in WIDTHS:
                ctx = _ctx(b, admin, w)
                pg = ctx.new_page()
                pg.goto(app + f"/people/{uid}", wait_until="networkidle")
                _shot(pg, f"g1-coverage-{tag}")
                pg.fill('#coverage input[name="words"]', "also dispatch time at Coimbatore")
                pg.click('#coverage .cov-words button[type="submit"]')
                pg.wait_for_selector("#coverage .cov-found")
                _shot(pg, f"g2-coverage-in-your-words-{tag}")
                pg.goto(app + "/people?tab=coverage", wait_until="networkidle")
                _shot(pg, f"h1-who-covers-what-{tag}")
                if pg.query_selector(".cover-gap button"):
                    pg.click(".cover-gap button")
                    pg.wait_for_selector(".pdraft")
                    _shot(pg, f"h2-suggest-a-person-{tag}")
                ctx.close()
                ctx = _ctx(b, rohit, w)
                pg = ctx.new_page()
                pg.goto(app + "/sweep", wait_until="networkidle")
                _shot(pg, f"i-member-sweep-{tag}")
                pg.goto(app + "/forecasts", wait_until="networkidle")
                _shot(pg, f"j-member-forecasts-{tag}")
                ctx.close()
            b.close()
