# SPDX-License-Identifier: Apache-2.0
"""0.61 (speed): Ask Othor AI and System Health open over Home as it was drawn, in place, with
the panel alone (Home under it isn't fetched or redrawn), and closing them (×, Back) asks the
server for nothing; Home is as it was."""

from __future__ import annotations

import pytest

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser


def test_home_panels_open_alone_and_close_without_a_request(night):  # noqa: F811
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
        asked: list[tuple[str, str | None]] = []
        pg.on(
            "request",
            lambda r: (
                asked.append((r.url, r.headers.get("x-othor-panel"))) if "/home" in r.url else None
            ),
        )
        pg.goto(app + "/home", wait_until="domcontentloaded")
        pg.evaluate("document.getElementById('main').dataset.drawn = 'first'")
        main_before = pg.inner_html("#main")
        for opener, panel in (
            ('a[data-panel][href*="subject=ask"]', "#othor-chat"),
            ('a[href="/home?panel=lights"]', ".panel.wide"),
        ):
            asked.clear()
            pg.locator(opener).first.click()
            pg.wait_for_selector(panel, state="visible", timeout=5000)
            assert [h for _u, h in asked] == ["overlay"], asked  # the panel alone, once
            assert pg.evaluate("document.getElementById('main').dataset.drawn") == "first"
            asked.clear()
            pg.locator(f"{panel} a[aria-label='Close']").first.click()
            pg.wait_for_selector(panel, state="detached", timeout=5000)
            assert asked == [], asked  # closing asks for nothing
            assert pg.url.endswith("/home")
            assert pg.inner_html("#main") == main_before
        b.close()
