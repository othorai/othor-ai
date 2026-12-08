# SPDX-License-Identifier: Apache-2.0
"""The app's own screens and the night's own figures for the evening post of 10 Dec 2026, "Just
under the limit" (Signal analysis), and the morning post of 11 Dec 2026, "Indicators and
warnings" (Tradecraft). Dev only, run by hand (needs `make dev`; the sample sources are seeded if
empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_11dec.py -s -p no:cacheprovider -o addopts=""

The sample company's night of 1 Nov 2026, no model. Writes tests/ui/blog_11dec_night.json (what
the night's Process artefact check stored and Sweep's "Also found" says of it; each watch as the
night evaluated it, and the 90-day replay of each that has one, by the engine's own
`watches.replay`) and full-page screenshots to ~/Desktop/othor-preview/blog-2026-12-10/raw/, which
make_blog_11dec_figures.py cuts for the posts."""

from __future__ import annotations

import datetime as dt
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from tests.integration.run_world import WATCHES
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "Desktop" / "othor-preview" / "blog-2026-12-10" / "raw"


HIDE_OWNER = """(() => { for (const t of document.querySelectorAll('table')) {
  const hs = [...t.querySelectorAll('thead th')];
  const i = hs.findIndex(h => h.textContent.trim() === 'Owner');
  if (i < 0) continue;
  for (const r of t.querySelectorAll('tr')) {
    const c = r.children[i]; if (c) c.style.display = 'none'; } } })()"""


NARROW = """(() => { const t = document.querySelector('table'); if (!t) return;
  t.style.width = '860px'; t.style.tableLayout = 'auto';
  for (const r of t.querySelectorAll('tr')) {
    const c = r.lastElementChild; if (c) c.style.display = 'none'; } })()"""


def _port() -> int:
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return int(so.getsockname()[1])


def _numbers(svc: Any, cid: Any, rid: Any) -> dict[str, Any]:
    from othor.core.tenancy import tenant_scope
    from othor.engine import watches
    from othor.engine.models import Run
    from othor.web import sweep_view

    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        rv = sweep_view.load(s, svc.settings, run, run.run_date)
        assert rv is not None
        art = [r for r in rv.results if r["detector"] == "process_artefact"]
        also = [a for a in sweep_view.also_found(rv) if a["detector"] == "process_artefact"]
        bins = [
            b
            for p in sweep_view.probe_files(rv).values()
            for b in p.get("bins") or []
            if b.get("key") == "approval_limit"
        ]
        rows = sweep_view.watching(rv, s)
        series = sweep_view.series_of(rv)
        end = run.run_date - dt.timedelta(days=1)
        replays = {}
        for label, ind, thr, _owner, _since in WATCHES:
            if ind["kind"] == "finding_slot":
                continue
            rep = watches.replay(ind, series, thr, "above", end)
            replays[label] = {"indicator": ind, **rep}
        return {
            "night": run.run_date.isoformat(),
            "artefact": [
                {
                    k: r.get(k)
                    for k in ("p_value", "q_value", "statistic", "effect", "slots", "reason")
                }
                for r in art
            ],
            "also_found": [{"title": a["title"], "line": a["line"]} for a in also],
            "bins": bins,
            "watches": [{k: v for k, v in w.items() if k != "id"} for w in rows],
            "replays": replays,
        }


def test_blog_11dec(night) -> None:  # noqa: F811
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, _h, cid, rid, svc = night
    out = _numbers(svc, cid, rid)
    text = json.dumps(out, indent=1, default=str)
    (ROOT / "tests" / "ui" / "blog_11dec_night.json").write_text(text + "\n")
    print(text[:4000])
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
    from playwright.sync_api import sync_playwright

    RAW.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
            ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            pg.goto(app + "/sweep", wait_until="networkidle")
            if pg.locator("#also-found").count():
                pg.evaluate("document.getElementById('also-found').open = true")
                pg.wait_for_timeout(300)
                for i in range(pg.locator("#also-found li").count()):
                    li = pg.locator("#also-found li").nth(i)
                    if "under the" in (li.inner_text() or ""):
                        li.scroll_into_view_if_needed()
                        li.screenshot(path=str(RAW / f"also-artefact-{tag}.png"))
                pg.locator("#also-found").screenshot(path=str(RAW / f"also-{tag}.png"))
            pg.screenshot(path=str(RAW / f"sweep-{tag}.png"), full_page=True)
            pg.goto(app + "/sweep?tab=watching", wait_until="networkidle")
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(RAW / f"watching-{tag}.png"), full_page=True)
            # the list without its Owner column (the post names no one; the column is the
            # watch's owner, as the Business Model has them)
            pg.evaluate(HIDE_OWNER)
            if tag == "1440":  # the post's column is 720 px: the list at a width that reads there
                pg.evaluate(NARROW)
            pg.wait_for_timeout(200)
            tbl = pg.locator("table").first
            if tbl.count():
                tbl.scroll_into_view_if_needed()
                tbl.screenshot(path=str(RAW / f"watching-table-{tag}.png"))
            pg.screenshot(path=str(RAW / f"watching-noowner-{tag}.png"), full_page=True)
            # each watch's own page (5d): its alert line and the 90-day replay
            links = pg.locator("a[href*='/sweep/watch/']")
            hrefs = sorted({links.nth(i).get_attribute("href") or "" for i in range(links.count())})
            for k, href in enumerate(hrefs):
                pg.goto(app + href, wait_until="networkidle")
                pg.wait_for_timeout(400)
                pg.screenshot(path=str(RAW / f"watch{k}-{tag}.png"), full_page=True)
            ctx.close()
        b.close()
    server.should_exit = True
    th.join(5)
    print("screens in", RAW)
