# SPDX-License-Identifier: Apache-2.0

"""The computed figures and the app screenshots inside the two posts of 29 Nov 2026, "Pearl
Harbor: the warnings were there" (Stories from tradecraft, 09:00) and "Why Othor AI asks you
questions" (Why Othor AI, 18:00). Dev only, run by hand (needs `make dev`; the sample sources
are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_29nov.py -s -p no:cacheprovider -o addopts=""

From the sample company's night of Sun 1 Nov 2026, as the current code runs it:
  - every result of the eleven core checks, sorted by the first gate that stopped it (the same
    sort as preview_blog_significant.py), and what each finding is about;
  - the open questions on Home with their suggested answers and computed reasons;
  - screenshots of the questions in Othor AI's chat panel on Home.
The counts go to tests/ui/blog_29nov.json (read by othor_site/scripts/make_blog_29nov_figures.py);
the screenshots, as webp, into othor_site/static/site/blog/why-othor-ai-asks-you-questions/."""

from __future__ import annotations

import io
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from othor.core import fmt
from othor.core.tenancy import tenant_scope
from othor.ontology.models import Question
from tests.ui.preview_blog_significant import funnel
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
ASKS = ROOT / "othor_site" / "static" / "site" / "blog" / "why-othor-ai-asks-you-questions"


def _port() -> int:
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return int(so.getsockname()[1])


def _save(png: bytes, path: Path) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(png)).convert("RGB").save(path, "WEBP", quality=90, method=6)


def test_blog_29nov(night, sample, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, _h, cid, rid, svc = night
    root = Path(svc.settings.data_dir)
    files = sorted(p for p in root.glob("**/detection.json") if str(rid) in str(p)) or sorted(
        root.glob("**/detection.json")
    )
    assert files, "detection.json for the night"
    results = json.loads(files[-1].read_text())
    counts = funnel(results)
    with svc.sf() as s, tenant_scope(cid):
        qs = [
            {
                "kind": q.kind,
                "status": q.status,
                "text": q.text,
                "why": q.why,
                "needs": (q.subject or {}).get("needs"),
                "cards": [
                    {"label": c.get("label"), "sub": c.get("sub"), "key": c.get("key")}
                    for c in (q.subject or {}).get("suggestions") or []
                ],
                "pick": ((q.subject or {}).get("decide") or {}).get("pick"),
                "pool": [
                    {k: p.get(k) for k in ("a", "b", "agree", "weeks", "lag")}
                    for p in (q.subject or {}).get("pool") or []
                ][:8],
            }
            for q in s.scalars(sa.select(Question).order_by(Question.rank_key))
        ]
    path = ROOT / "tests" / "ui" / "blog_29nov.json"
    kept = json.loads(path.read_text()) if path.is_file() else {}
    # the other night's question (preview_blog_29nov_quiet.py) stays as it is
    out = {"funnel": counts, "questions": qs}
    if "quiet_night" in kept:
        out["quiet_night"] = kept["quiet_night"]
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=2, ensure_ascii=False))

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

    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        ctx = b.new_context(viewport={"width": 1440, "height": 2600}, device_scale_factor=2)
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        pg.goto(app + "/home?panel=othor&subject=questions", wait_until="networkidle")
        # the panel's message was written just now by the real clock: date it to the night's
        # morning (the app's clock, 8:30 AM IST on 1 Nov) and read "Today" against that morning
        from othor.setup.models import ChatMessage

        with svc.sf() as s, tenant_scope(cid):
            for m in s.scalars(sa.select(ChatMessage)):
                m.created_at = env.clock.t
            s.commit()
        said = fmt.said_at
        monkeypatch.setattr(fmt, "said_at", lambda t, now=None: said(t, now or env.clock.t))
        pg.reload(wait_until="networkidle")
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(500)
        box = pg.locator("#othor-chat").bounding_box()
        items = pg.locator("#othor-chat li.oc-item")
        assert box and items.count() == 3
        first, third = items.nth(0).bounding_box(), items.nth(2).bounding_box()
        acts = pg.locator("#othor-chat .oc-actions").bounding_box()
        assert first and third and acts
        x, w = box["x"], box["width"]
        # the panel's opening and the first question (two systems disagree); only the panel,
        # never the Home page behind it
        _save(
            pg.screenshot(
                clip={
                    "x": x,
                    "y": box["y"],
                    "width": w,
                    "height": first["y"] + first["height"] + 8 - box["y"],
                }
            ),
            ASKS / "two-systems.webp",
        )
        # the third question (a check that needs the owner), its suggestion and Apply
        _save(
            pg.screenshot(
                clip={
                    "x": x,
                    "y": third["y"] - 16,
                    "width": w,
                    "height": acts["y"] + acts["height"] + 24 - (third["y"] - 16),
                }
            ),
            ASKS / "suggested-pair.webp",
        )
        b.close()
    server.should_exit = True
    th.join(5)
