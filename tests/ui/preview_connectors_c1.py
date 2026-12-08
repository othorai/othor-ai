# SPDX-License-Identifier: Apache-2.0
"""Previews of Connectors Set 1 (C1) for the owner. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_connectors_c1.py -s -p no:cacheprovider \
        -o addopts=""

Add source with the nine kinds, and the SQL Server and BigQuery connect panels (step 1 open, so
the read-only statements show). Desktop (1440) and phone (390) into
~/Desktop/othor-preview/connectors-c1/, with all-screens.html to see them on one page."""

from __future__ import annotations

import html
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

from tests.web.conftest import BASE, Env, env  # noqa: F401
from tests.web.test_sources_web import _host, _to_sources

OUT = Path.home() / "Desktop" / "othor-preview" / "connectors-c1"
ROOT = Path(__file__).resolve().parents[2]
SHOTS = [
    ("01-add-source-nine-kinds", "/sources?panel=add", "Add source: the nine kinds"),
    ("02-connect-sql-server", "/sources?panel=connect&kind=sqlserver", "Connect SQL Server"),
    ("03-connect-bigquery", "/sources?panel=connect&kind=bigquery", "Connect BigQuery"),
    ("04-connect-snowflake", "/sources?panel=connect&kind=snowflake", "Connect Snowflake"),
]


def test_preview_connectors_c1(env: Env) -> None:  # noqa: F811
    import uvicorn
    from playwright.sync_api import sync_playwright

    from tests.ui.preview_v026 import _port

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    _to_sources(env)
    _host(env)
    env.client.get(f"{_host(env)}/sources")
    OUT.mkdir(parents=True, exist_ok=True)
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
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width, tag in ((1440, ""), (390, "-phone")):
            ctx = b.new_context(viewport={"width": width, "height": 1000}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            for name, path, _title in SHOTS:
                pg.goto(app + path, wait_until="networkidle")
                if "connect" in path:  # step 1 open: the read-only statements
                    pg.evaluate(
                        "document.querySelector('details.conn-step')?.setAttribute('open', '')"
                    )
                else:  # the nine kinds unfolded
                    pg.evaluate(
                        "document.querySelectorAll('details.src-more').forEach(d => d.open = true)"
                    )
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(OUT / f"{name}{tag}.png"), full_page=True)
            ctx.close()
        b.close()
    server.should_exit = True
    th.join(5)
    cards = "\n".join(
        f'<section><h2>{html.escape(t)}</h2><div class="row">'
        f'<img src="{n}.png" alt="{html.escape(t)}, desktop">'
        f'<img class="phone" src="{n}-phone.png" alt="{html.escape(t)}, phone"></div></section>'
        for n, _p, t in SHOTS
    )
    (OUT / "all-screens.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Connectors Set 1</title>"
        "<style>body{font:15px system-ui;margin:24px;background:#f6f8fa}"
        "h1{font-size:22px}h2{font-size:16px;margin:28px 0 10px}"
        ".row{display:flex;gap:16px;align-items:flex-start}"
        "img{width:70%;border:1px solid #d0d7de;border-radius:8px;background:#fff}"
        "img.phone{width:22%}</style><h1>Connectors Set 1 (C1) · previews</h1>" + cards
    )
    print("previews in", OUT)
