# SPDX-License-Identifier: Apache-2.0
"""0.42 Sweep › Smaller changes previews (owner, 25 Nov 2026; docs/plans/v0.42-smaller-changes.md).
Dev only, run by hand (needs `make dev && make seed`; the sample is read only):

    .venv/bin/python -m pytest tests/ui/preview_v042_smaller.py -s -p no:cacheprovider -o addopts=""

On the sample's 1 Nov night: Sweep's ⋯ menu open, the page (All and Good news), the Watch panel
over it, a muted row with Undo, and the empty state. Desktop (1280) and phone (390), to
~/Desktop/othor-preview/v0.42/smaller-changes/."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import Any, cast

import pytest

from othor.web import smaller_view as smv
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_smaller_web import _picked
from tests.web.test_sweep_web import _post, night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "v0.42" / "smaller-changes"


def test_preview(night: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    env, h, cid, rid, svc = night
    OUT.mkdir(parents=True, exist_ok=True)
    rv, picked = _picked(svc, cid, rid)
    watch_fp = next(
        p["finding"]["fingerprint"] for p in picked if p["finding"]["detector"] == "changepoint"
    )
    import uvicorn

    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = int(so.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(cast(Any, env.app), host="127.0.0.1", port=port, log_level="warning")
    )
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    cookies = [
        {
            "name": c.name,
            "value": c.value,
            "domain": c.domain or f"indigothread.{BASE}",
            "path": c.path or "/",
        }
        for c in env.client.cookies.jar
    ]
    base = f"http://indigothread.{BASE}:{port}"
    from playwright.sync_api import sync_playwright

    def shots(tag_pages: list[tuple[str, str, bool]]) -> None:
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            for width, tag in ((1280, "1280"), (390, "390")):
                ctx = b.new_context(viewport={"width": width, "height": 900}, device_scale_factor=2)
                ctx.add_cookies(cookies)  # type: ignore[arg-type]
                pg = ctx.new_page()
                errors: list[str] = []
                pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                for name, path, full in tag_pages:
                    pg.goto(base + path, wait_until="networkidle")
                    if name == "sweep-menu":
                        pg.click("details.top-more > summary")
                        pg.wait_for_timeout(200)
                    pg.screenshot(path=str(OUT / f"{name}-{tag}.png"), full_page=full)
                assert not errors, errors
                ctx.close()
            b.close()

    shots(
        [
            ("sweep-menu", "/sweep", False),
            ("smaller-all", "/sweep/smaller", True),
            ("smaller-good-news", "/sweep/smaller?show=good", True),
            (
                "smaller-watch-panel",
                f"/sweep/smaller?run={rv.run.number}&panel=watch&fp={watch_fp}",
                False,
            ),
        ]
    )
    # one muted, with Undo at the foot of the list
    _post(env, h, f"/sweep/finding/{picked[0]['finding']['fingerprint']}/mute?back=smaller")
    shots([("smaller-muted", "/sweep/smaller", True)])
    # the empty state: a night with nothing smaller
    monkeypatch.setattr(smv, "select", lambda *a, **k: [])
    monkeypatch.setattr(smv, "_OUTSIDE", [])
    shots([("smaller-empty", "/sweep/smaller", True)])
    server.should_exit = True
    th.join(5)
    print("previews in", OUT)
