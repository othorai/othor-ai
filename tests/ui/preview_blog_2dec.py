# SPDX-License-Identifier: Apache-2.0

"""The app screenshots inside the evening post of 2 Dec 2026, "Plain words first, the method one
click away" (Why Othor AI, 18:00). Dev only, run by hand (needs `make dev`; the sample sources
are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_2dec.py -s -p no:cacheprovider -o addopts=""

From the sample company's night of Sun 1 Nov 2026, as the current code runs it: one Sweep
finding (the widening spread in dispatch time) as its panel shows it, on its first tab (the
finding in words) and on "How is this calculated?" (the method and settings). The panel's words
go to tests/ui/blog_2dec.json (the post quotes them); the screenshots, as webp, into
othor_site/static/site/blog/plain-words-first/. Set PREVIEW_DIR to also keep the full pages."""

from __future__ import annotations

import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "othor_site" / "static" / "site" / "blog" / "plain-words-first"


def _port() -> int:
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return int(so.getsockname()[1])


def _save(png: bytes, path: Path) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(png)).convert("RGB").save(path, "WEBP", quality=90, method=6)


def _words(html: str) -> str:
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def test_blog_2dec(night, sample) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).all()
        f = next(r for r in rows if r.detector == "rising_variance")
        fp = f.fingerprint
    words = {
        tab: _words(env.client.get(f"{h}/sweep/finding/{fp}?tab={tab}").text)
        for tab in ("finding", "test")
    }
    (ROOT / "tests" / "ui" / "blog_2dec.json").write_text(
        json.dumps({"fp": fp, "words": words}, indent=2, ensure_ascii=False) + "\n"
    )

    import uvicorn

    port = _port()
    server = uvicorn.Server(
        uvicorn.Config(cast(Any, env.app), host="127.0.0.1", port=port, log_level="warning")
    )
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    app = f"http://indigothread.{BASE}:{port}"
    cookies = [
        {
            "name": c.name,
            "value": c.value,
            "domain": c.domain or f"indigothread.{BASE}",
            "path": c.path or "/",
        }
        for c in env.client.cookies.jar
    ]
    keep = Path(os.environ["PREVIEW_DIR"]) if os.environ.get("PREVIEW_DIR") else None
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        ctx = b.new_context(viewport={"width": 1440, "height": 1800}, device_scale_factor=2)
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        for tab, name in (("finding", "finding"), ("test", "method")):
            pg.goto(f"{app}/sweep/finding/{fp}?tab={tab}", wait_until="networkidle")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(400)
            if keep:
                keep.mkdir(parents=True, exist_ok=True)
                pg.screenshot(path=str(keep / f"app-{name}-full.png"), full_page=True)
            # the panel down to the end of its words: not the empty space under them, nor the
            # footer pinned to the panel's bottom
            box = pg.locator("aside.panel").bounding_box()
            assert box, "the finding's panel"
            end = pg.evaluate(
                """() => Math.max(...[...document.querySelectorAll('aside.panel *')]
                .filter(e => !e.closest('.panel-foot-row') && !e.children.length
                    && e.getClientRects().length)
                .map(e => e.getBoundingClientRect().bottom))"""
            )
            png = pg.screenshot(
                clip={
                    "x": box["x"],
                    "y": box["y"],
                    "width": box["width"],
                    "height": end + 28 - box["y"],
                }
            )
            _save(png, OUT / f"{name}.webp")
            if keep:
                (keep / f"app-{name}.png").write_bytes(png)
        b.close()
