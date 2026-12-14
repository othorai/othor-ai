# SPDX-License-Identifier: Apache-2.0
"""0.45 (owner, 3 Dec 2026): the Ask Othor AI panel widens by dragging its left edge, from 440 px
to 60% of the screen; the width is kept in this browser for every page, a double-click puts it
back, ← → move it from the keyboard, and a phone keeps the full-screen panel with no handle."""

from __future__ import annotations

import pytest

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser

PANEL = "/sweep?panel=othor&subject=ask"


def _width(pg) -> float:
    return pg.locator("#othor-chat").evaluate("e => e.getBoundingClientRect().width")


def test_drag_widens_the_ask_panel_and_it_stays(night):  # noqa: F811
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
        pg.goto(app + PANEL, wait_until="networkidle")
        assert _width(pg) == pytest.approx(440, abs=1)
        grip = pg.locator("#othor-chat > .ask-grip")
        assert grip.count() == 1
        box = grip.bounding_box()
        assert box
        y = box["y"] + box["height"] / 2
        x = box["x"] + box["width"] / 2

        # drag left 300 px: wider by about that much
        pg.mouse.move(x, y)
        pg.mouse.down()
        pg.mouse.move(x - 150, y, steps=5)
        pg.mouse.move(x - 300, y, steps=5)
        pg.mouse.up()
        assert _width(pg) == pytest.approx(740, abs=4)

        # never past 60% of the screen, never under today's width
        pg.mouse.move(x - 300, y)
        pg.mouse.down()
        pg.mouse.move(20, y, steps=5)
        pg.mouse.up()
        assert _width(pg) == pytest.approx(864, abs=1)
        grip.focus()
        for _ in range(40):
            pg.keyboard.press("ArrowRight")
        assert _width(pg) == pytest.approx(440, abs=1)
        pg.keyboard.press("End")
        assert _width(pg) == pytest.approx(864, abs=1)

        # kept on another page in the same browser
        pg.goto(app + "/home?panel=othor&subject=ask", wait_until="networkidle")
        assert _width(pg) == pytest.approx(864, abs=1)

        # a double-click puts it back, and that is kept too
        pg.locator("#othor-chat > .ask-grip").dblclick()
        assert _width(pg) == pytest.approx(440, abs=1)
        pg.reload(wait_until="networkidle")
        assert _width(pg) == pytest.approx(440, abs=1)

        # a phone: full screen, no handle
        phone = b.new_context(viewport={"width": 390, "height": 844})
        phone.add_cookies(
            [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
        )
        pp = phone.new_page()
        pp.goto(app + PANEL, wait_until="networkidle")
        assert _width(pp) == pytest.approx(390, abs=1)
        assert not pp.locator("#othor-chat > .ask-grip").is_visible()
        b.close()
