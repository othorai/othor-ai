# SPDX-License-Identifier: Apache-2.0
"""The app's own What's ahead and its figures for "What's ahead" (Inside the product, 14 Dec 2026,
09:00). Dev only, run by hand (needs `make dev`; the sample sources are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_14dec_ahead.py -s -p no:cacheprovider \
        -o addopts=""

The sample company's night of 1 Nov 2026, no model. Writes tests/ui/blog_14dec_ahead.json: each
brief's What's ahead rows as the issue stored them (name, sentence, card, the (i)'s lines, or the
reason it says nothing), and the history, forecast and goal behind each row's chart; and
screenshots of the brief page's What's ahead section (only that section: the brief's headline is
left out) to ~/Desktop/othor-preview/blog-2026-12-14/raw/, which make_blog_14dec_ahead_figures.py
cuts."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from tests.ui.preview_blog_11dec import _port
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "Desktop" / "othor-preview" / "blog-2026-12-14" / "raw"
OUT = ROOT / "tests" / "ui" / "blog_14dec_ahead.json"


def test_blog_14dec_ahead(night) -> None:  # noqa: F811
    from othor.briefs import ahead as ah
    from othor.briefs.models import BriefIssue
    from othor.core.tenancy import tenant_scope

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, _h, cid, rid, svc = night
    out: dict[str, Any] = {
        "night": "2026-11-01",
        "source": "tests/ui/preview_blog_14dec_ahead.py: the sample night of 1 Nov 2026, no model",
        "briefs": [],
    }
    with svc.sf() as s, tenant_scope(cid):
        issues = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).all()
        ids = []
        for i in issues:
            rows = []
            for r in i.body.get("ahead") or []:
                rows.append(
                    {
                        "metric": r["metric"],
                        "name": r["name"],
                        "grain": r.get("grain"),
                        "says": r.get("says"),
                        "weak": ah.weak(r) if r.get("says") else None,
                        "why": r.get("why"),
                        "card": r.get("card"),
                        "about": ah.about(r) if r.get("says") else [],
                        "chart": json.loads(r["chart"]) if r.get("chart") else None,
                    }
                )
            out["briefs"].append({"id": str(i.brief_id), "rows": rows})
            ids.append(str(i.brief_id))
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str)[:8000])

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
    from playwright.sync_api import sync_playwright

    RAW.mkdir(parents=True, exist_ok=True)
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
        for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
            ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            for n, bid in enumerate(ids):
                pg.goto(app + f"/brief/{bid}", wait_until="networkidle")
                pg.wait_for_timeout(500)
                sec = pg.locator("section.ahead")
                if sec.count():
                    sec.first.screenshot(path=str(RAW / f"ahead-{n}-{tag}.png"))
                    # the (i) of the first row with a sentence, opened
                    btn = pg.locator("section.ahead .ahead-says button, section.ahead details")
                    if btn.count():
                        try:
                            btn.first.click()
                            pg.wait_for_timeout(400)
                            sec.first.screenshot(path=str(RAW / f"ahead-{n}-open-{tag}.png"))
                        except Exception as e:
                            print("no (i):", e)
                pg.screenshot(path=str(RAW / f"brief-{n}-{tag}.png"), full_page=True)
            ctx.close()
        b.close()
    server.should_exit = True
    th.join(5)
