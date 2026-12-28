# SPDX-License-Identifier: Apache-2.0
"""The Detailed Sweep report's night for the blog post of Wed 30 Dec 2026, 18:00. Dev only, by hand:

    .venv/bin/python -m pytest tests/ui/capture_blog_30dec_report.py -s -o addopts=""

On the sample company's 1 Nov 2026 night: the report's own steps and tables, as the page shows them,
to tests/ui/blog_30dec_a_night.json, and the page itself (desktop and phone, 2x) to
OTHOR_BLOG_SHOTS, a folder, when it is set."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from othor.core.tenancy import tenant_scope
from othor.web import sweep_report as srp
from tests.ui.shots_sweep_061 import _cookies, _serve
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_report_web import _load
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path(__file__).with_name("blog_30dec_a_night.json")


def test_capture(night: Any) -> None:  # noqa: F811
    env, _h, cid, rid, svc = night
    with tenant_scope(cid):
        s, run, rv = _load(svc, cid, rid)
        with s:
            r = srp.report(rv, s, svc.settings)
            number, date = run.number, run.run_date
            floor = rv.doc.get("summary") or {}
    keep = {
        "date": str(date),
        "line": r["line"],
        "check": r["check"],
        "counts": r["counts"],
        "steps": [
            {k: x.get(k) for k in ("key", "label", "n", "sub")} for x in r["funnel"]["steps"]
        ],
        "chance": next(x.get("chance") for x in r["funnel"]["steps"] if x["key"] == "held"),
        "sections": [
            {
                "id": x["id"],
                "title": x["title"],
                "rows": [
                    {k: v for k, v in row.items() if not k.startswith("_")} for row in x["rows"]
                ],
            }
            for x in r["sections"]
        ],
        "summary": floor,
    }
    OUT.write_text(json.dumps(keep, indent=1, ensure_ascii=False, default=str) + "\n")
    folder = os.environ.get("OTHOR_BLOG_SHOTS")
    if not folder:
        return
    from playwright.sync_api import sync_playwright

    server, port = _serve(env.app)
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for w in (1440, 390):
            ctx = b.new_context(viewport={"width": w, "height": 1000}, device_scale_factor=2)
            ctx.add_cookies(_cookies(env.client))  # type: ignore[arg-type]
            pg = ctx.new_page()
            pg.goto(
                f"http://indigothread.{BASE}:{port}/sweep/report?run={number}",
                wait_until="networkidle",
            )
            pg.screenshot(path=f"{folder}/report-{w}.png", full_page=True)
            ctx.close()
        b.close()
    server.should_exit = True
