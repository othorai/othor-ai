# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: E501
"""Built-page screenshots of Sweep by brief and the Detailed Sweep report (0.61.0). Dev only, run
by hand:

    .venv/bin/python -m pytest tests/ui/shots_sweep_061.py -s -p no:cacheprovider -o addopts=""

On the sample's 1 Nov night: Sweep and the report on a desktop and a phone, a funnel chip opened
in place, and (where the enterprise features are in the tree) a North member's Sweep and report.
Writes to ~/Desktop/othor-preview/checks-tile/built/; prints any element that overflows."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import Any, cast

import pytest
import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.engine.models import Run
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "checks-tile" / "built"

CHECK_JS = """() => { const o = [];
  document.querySelectorAll('.app-main *').forEach(e => { const cs = getComputedStyle(e); if (e.offsetParent === null && cs.position !== 'fixed') return;
    if (e.closest('svg') || ['TABLE','TBODY','THEAD','TR','COLGROUP','COL'].includes(e.tagName)) return;
    if (e.scrollWidth > e.clientWidth + 1 && cs.overflowX === 'visible' && cs.display !== 'inline') o.push('overflow ' + e.tagName + '.' + e.className + ' ' + e.textContent.trim().slice(0, 24));
    if ([...e.childNodes].some(n => n.nodeType === 3 && n.nodeValue.trim()) && parseFloat(cs.fontSize) < 11) o.push('small ' + cs.fontSize + ' ' + e.textContent.trim().slice(0, 20)); });
  return {issues: o.slice(0, 12), page_overflow: document.documentElement.scrollWidth > innerWidth}; }"""


def _serve(app: Any) -> tuple[Any, int]:
    import uvicorn

    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = int(so.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(cast(Any, app), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server, port


def _cookies(client: Any) -> list[dict[str, Any]]:
    return [
        {
            "name": c.name,
            "value": c.value,
            "domain": c.domain or f"indigothread.{BASE}",
            "path": c.path or "/",
        }
        for c in client.cookies.jar
    ]


def _shots(b: Any, base: str, cookies: list[dict[str, Any]], number: int, tag: str) -> None:
    for w in (1440, 390):
        ctx = b.new_context(
            viewport={"width": w, "height": 900 if w > 400 else 844}, device_scale_factor=2
        )
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        ph = "" if w > 400 else "-phone"
        pg.goto(base + f"/sweep?run={number}", wait_until="networkidle")
        pg.screenshot(path=str(OUT / f"{tag}1-sweep{ph}.png"))
        pg.screenshot(path=str(OUT / f"{tag}1b-sweep-full{ph}.png"), full_page=True)
        print(tag, "SWEEP", w, pg.evaluate(CHECK_JS))
        pg.goto(base + f"/sweep/report?run={number}", wait_until="networkidle")
        pg.screenshot(path=str(OUT / f"{tag}2-report{ph}.png"))
        pg.screenshot(path=str(OUT / f"{tag}2b-report-full{ph}.png"), full_page=True)
        print(tag, "REPORT", w, pg.evaluate(CHECK_JS))
        chip = pg.locator(".sr-chip[data-g='small']")
        if chip.count():
            chip.first.click()
            pg.wait_for_timeout(900)
            pg.mouse.move(2, 2)
            pg.screenshot(path=str(OUT / f"{tag}3-report-group-open{ph}.png"))
        if w > 400:
            pg.evaluate("() => scrollTo(0, 0)")
            box = pg.locator(".sr-fc").nth(3).bounding_box()
            if box:
                pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                pg.wait_for_timeout(200)
                pg.screenshot(path=str(OUT / f"{tag}4-funnel-hover.png"))
        ctx.close()


def test_shots_sweep_061(night: Any) -> None:  # noqa: F811
    env, _h, cid, rid, svc = night
    OUT.mkdir(parents=True, exist_ok=True)
    with svc.sf() as s, tenant_scope(cid):
        number = s.scalars(sa.select(Run.number).where(Run.id == rid)).one()
    server, port = _serve(env.app)
    base = f"http://indigothread.{BASE}:{port}"
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        _shots(b, base, _cookies(env.client), number, "A-")
        b.close()
    server.should_exit = True


def test_shots_sweep_061_member(
    tmp_path: Any,
    tmp_path_factory: Any,
    sample: Any,  # noqa: F811
    need_sources: Any,  # noqa: F811
) -> None:
    members = pytest.importorskip("othor_ee.tests.members_world")
    OUT.mkdir(parents=True, exist_ok=True)
    with members.member_night(tmp_path, tmp_path_factory, sample) as (
        env,
        _h,
        cid,
        rid,
        svc,
        mc,
        _uid,
    ):
        with svc.sf() as s, tenant_scope(cid):
            number = s.scalars(sa.select(Run.number).where(Run.id == rid)).one()
        server, port = _serve(env.app)
        base = f"http://indigothread.{BASE}:{port}"
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            _shots(b, base, _cookies(mc), number, "M-")
            b.close()
        server.should_exit = True
