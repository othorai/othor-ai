# SPDX-License-Identifier: Apache-2.0
"""#235 (1 Dec 2026, 0.43.3): Enter in the Business Model's "Update your Business Model" panel
looked as if it hadn't sent. A change waits on Othor AI for seconds, with nothing on screen. Now
the line shows in the chat at once with a working line under it and the box empties; Enter sends
again on the next turn. #237: a panel link has no busy cursor or dimming of its own."""

from __future__ import annotations

import pytest

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser

BOX = "#othor-chat textarea[data-enter-send]"


def test_enter_sends_and_the_line_shows_at_once(night):  # noqa: F811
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
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        posts: list[str] = []
        pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        pg.goto(app + "/ontology", wait_until="networkidle")
        link = pg.locator('a[href="/ontology?panel=othor&subject=ontology"].btn').first
        assert link.evaluate("a => getComputedStyle(a).cursor") != "progress"
        link.click()
        # #237: no busy cursor or dimming on the link while its panel opens
        assert link.get_attribute("aria-busy") is None
        pg.wait_for_selector(BOX)

        held: list = []  # Othor AI takes seconds to draft a change: the post waits for us
        pg.route("**/othor/reply", lambda route: held.append(route))
        for n in range(2):
            box = pg.locator(BOX).last
            box.click()
            pg.keyboard.type(f"Rebates are booked to account 4410, turn {n}")
            sent = len(posts)
            pg.keyboard.press("Enter")
            # at once: the line in the chat, a working line, the box empty
            pg.wait_for_function(
                "t => [...document.querySelectorAll('.panel.chat .msg-user')]"
                ".some(e => e.textContent.includes(t))",
                arg=f"turn {n}",
                timeout=1000,
            )
            assert pg.locator(".panel.chat .ans-working").count() == 1
            assert pg.locator(BOX).last.input_value() == ""
            held.pop().continue_()
            assert len(posts) > sent, "Enter posted the line"
            # the reply redraws the panel: the working line goes, the sent line stays
            pg.wait_for_selector(".panel.chat .ans-working", state="detached")
            assert pg.locator(BOX).last.input_value() == ""
        assert not errors, errors
        b.close()
