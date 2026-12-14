# SPDX-License-Identifier: Apache-2.0
"""0.43.3 (1 Dec live check on indigodemo): the first click on the top bar's "Ask Othor AI" on
Home opened nothing visible; it took a second click. One click opens the side panel, on Home and
on another page, straight after the page loads."""

from __future__ import annotations

import pytest

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser


def test_one_click_opens_the_ask_panel(night):  # noqa: F811
    from playwright.sync_api import sync_playwright

    env, *_ = night
    name, val = session_cookie(env).split("=", 1)
    with serve(env.app) as port, sync_playwright() as p:
        b = p.chromium.launch()
        app = f"http://indigothread.{BASE}:{port}"
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_cookies(
            [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
        )
        pg = ctx.new_page()
        for path in ("/home", "/sweep"):
            pg.goto(app + path, wait_until="domcontentloaded")
            pg.locator('a[data-panel][href*="subject=ask"]').first.click()
            pg.wait_for_selector("#othor-chat", state="visible", timeout=5000)
            assert pg.locator("#othor-chat textarea").first.is_visible()
            assert "panel=othor" in pg.url
        b.close()
