# SPDX-License-Identifier: Apache-2.0
"""Previews of the SAP pack (12 Dec 2026) for the owner. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_sap_pack.py -s -p no:cacheprovider -o addopts=""

A SQL Server source holding SAP Business One's tables (tests/fixtures/sap_b1), as Data sources
lists it and its Manage panel with the suggested plain name. Desktop (1440) and phone (390) into
~/Desktop/othor-preview/sap-pack/."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

from tests.web.conftest import BASE, Env, env  # noqa: F401
from tests.web.test_sources_web import _host, _to_sources

OUT = Path.home() / "Desktop" / "othor-preview" / "sap-pack"
ROOT = Path(__file__).resolve().parents[2]


def _b1_source(env: Env) -> str:  # noqa: F811
    import sqlalchemy as sa

    from othor.connectors import service
    from othor.connectors.models import SourceTable
    from othor.core.models import Company
    from othor.core.tenancy import system_scope, tenant_scope
    from tests.fixtures import sap_b1

    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s:
        with system_scope("preview"):
            cid = s.scalars(sa.select(Company.id).where(Company.slug == "indigothread")).one()
        with tenant_scope(cid):
            src = service.create_sql_source(
                s,
                svc.key,
                cid,
                kind="sqlserver",
                config={"host": "sap-db", "port": 1433, "database": "SBODEMOIN", "user": "ro"},
                password="x",
                actor="preview",
                in_setup=False,
            )
            src.status = "connected"
            src.last_test = {**(src.last_test or {}), "ok": True, "latency_ms": 38}
            s.flush()
            from othor.connectors import sap

            for i, name in enumerate(sorted(sap_b1.TABLES)):
                plain = sap.plain_table(name, []) or name
                s.add(
                    SourceTable(
                        source_id=src.id,
                        schema="dbo",
                        name=name,
                        use="metric_source",
                        looks_like=plain,
                        stable_key=f"k{i}",
                        row_count=1000 + i,
                    )
                )
            s.commit()
            return str(src.id)


def test_preview_sap_pack(env: Env) -> None:  # noqa: F811
    import uvicorn
    from playwright.sync_api import sync_playwright

    from tests.ui.preview_v026 import _port

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    _to_sources(env)
    sid = _b1_source(env)
    env.client.get(f"{_host(env)}/sources")
    OUT.mkdir(parents=True, exist_ok=True)
    port = _port()
    server = uvicorn.Server(
        uvicorn.Config(cast(Any, env.app), host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()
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
    shots = [
        ("01-data-sources", "/sources"),
        ("02-manage-plain-name", f"/sources?panel=manage&s={sid}"),
    ]
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width, tag in ((1440, ""), (390, "-phone")):
            ctx = b.new_context(viewport={"width": width, "height": 1000}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            for name, path in shots:
                pg.goto(app + path, wait_until="networkidle")
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(OUT / f"{name}{tag}.png"), full_page=True)
            ctx.close()
        b.close()
    server.should_exit = True
    print(f"\nSAP pack previews: {OUT}")
