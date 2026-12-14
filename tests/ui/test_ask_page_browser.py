# SPDX-License-Identifier: Apache-2.0
"""The Ask Othor AI page in a browser (Chat 2.0, 0.43): at 1440 and 390 px no sideways scroll in
any state; a conversation opens in place (no reload); the column folds and stays folded on the
next load (remembered in this browser); search filters the list in place; on a phone the chat is
full screen and History opens the list as a sheet."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.setup.models import ChatMessage
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser

QS = ("Who holds most of the order book?", "What did Sweep find last night?")


def _conversations(env: Any, h: str, svc: Any, cid: Any) -> list[str]:
    ids = []
    for q in QS:
        r = _post(
            env,
            h,
            "/othor/reply",
            {"subject": "ask", "text": q, "back": "/ask"},
            follow_redirects=False,
        )
        ids.append(parse_qs(urlsplit(r.headers["location"]).query)["c"][0])
    with svc.sf() as s, tenant_scope(cid):  # the first is from two days back: read-only
        for m in s.scalars(
            sa.select(ChatMessage).where(ChatMessage.thread_id == uuid.UUID(ids[0]))
        ):
            m.created_at = env.clock.t - dt.timedelta(days=2)
        s.commit()
    return ids


def _no_sideways(pg: Any, what: str) -> None:
    wide = pg.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert wide <= 0, (what, wide)


def test_the_ask_page_in_a_browser(night):  # noqa: F811
    from playwright.sync_api import sync_playwright

    env, h, cid, _rid, svc = night
    old, new = _conversations(env, h, svc, cid)
    name, val = session_cookie(env).split("=", 1)
    with serve(env.app) as port, sync_playwright() as p:
        b = p.chromium.launch()
        app = f"http://indigothread.{BASE}:{port}"
        for width in (1440, 390):
            ctx = b.new_context(viewport={"width": width, "height": 900})
            ctx.add_cookies(
                [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
            )
            pg = ctx.new_page()
            for path in (
                "/ask",
                f"/ask?c={new}",
                f"/ask?c={old}",
                f"/ask?c={old}&go=1",
                "/home?panel=othor&subject=ask",
                f"/sweep?panel=othor&subject=ask&c={new}",
            ):
                pg.goto(app + path, wait_until="networkidle")
                _no_sideways(pg, f"{width} {path}")
            pg.goto(app + "/ask", wait_until="networkidle")
            pg.evaluate("window.__still = true")
            if width == 1440:
                pg.click(f'#ask-list a[href="/ask?c={old}"]')
                pg.wait_for_selector(".ask-band")  # read-only, "as it was then"
                assert pg.evaluate("window.__still === true")  # in place, no reload
                assert f"c={old}" in pg.url
                # fold: a strip, and still folded on the next load
                pg.click(".ask-convs-head [data-ask-fold-toggle]")
                assert "is-folded" in pg.get_attribute(".ask-page", "class")
                pg.reload(wait_until="networkidle")
                assert "is-folded" in pg.get_attribute(".ask-page", "class")
                _no_sideways(pg, "folded")
                pg.evaluate("window.__still = true")
                pg.click(".ask-strip [data-ask-search]")
                assert "is-folded" not in pg.get_attribute(".ask-page", "class")
                pg.fill("#ask-q", "sweep")
                for _ in range(50):  # the list swaps in place after a short pause
                    if pg.locator("#ask-list .ask-conv").count() == 1:
                        break
                    pg.wait_for_timeout(100)
                assert pg.locator("#ask-list .ask-conv").count() == 1
                assert pg.evaluate("window.__still === true")
            else:
                assert not pg.is_visible(".ask-convs")  # the chat is full screen
                assert pg.is_visible(".ask-phone-head")
                pg.click("[data-ask-history]")
                pg.wait_for_selector(".ask-convs", state="visible")
                _no_sideways(pg, "history sheet")
            ctx.close()
        b.close()
