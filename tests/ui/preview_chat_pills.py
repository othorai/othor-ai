# SPDX-License-Identifier: Apache-2.0
"""Built screenshots of the chat pills (owner, 3 Dec 2026): a new chat's "From last night" and an
answer's next steps, at 420 and 390. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_chat_pills.py -s -p no:cacheprovider -o addopts=""

Recorded `chat_turn` steps, never a live model.
Into ~/Desktop/othor-preview/next-items/chat-pills/."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.ui.preview_v043_chat_ui import ROOT, Recorded, _ask, step
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "next-items" / "chat-pills"
PANEL = "/sweep?panel=othor&subject=ask"


def _shoot(app: str, cookie: tuple[str, str], shots: list[tuple[str, str, int]]) -> None:
    """The panel alone, top to bottom (the page behind it is left out)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for name, path, width in shots:
            ctx = b.new_context(viewport={"width": width, "height": 960}, device_scale_factor=2)
            ctx.add_cookies(
                [
                    {
                        "name": cookie[0],
                        "value": cookie[1],
                        "domain": f"indigothread.{BASE}",
                        "path": "/",
                    }
                ]
            )
            pg = ctx.new_page()
            pg.goto(app + path, wait_until="networkidle")
            pg.wait_for_timeout(300)
            pg.locator("#othor-chat").screenshot(path=str(OUT / f"{name}.png"))
            ctx.close()
        b.close()


def test_preview_chat_pills(night, monkeypatch) -> None:  # noqa: F811
    from othor.web.routes import othor_chat as routes

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    env, h, _cid, _rid, _svc = night
    rec = Recorded()
    monkeypatch.setattr(routes, "provider_for", lambda settings: rec)
    cookie: Any = tuple(session_cookie(env).split("=", 1))
    with serve(env.app) as port:
        app = f"http://indigothread.{BASE}:{port}"
        _shoot(
            app, cookie, [("built-new-chat-420", PANEL, 420), ("built-new-chat-390", PANEL, 390)]
        )
        rec.outs = [
            dict(x)
            for x in [
                step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
                step(
                    step="answer",
                    lead="Net revenue was **{n1}** in October, {n2} on September.",
                    story="South fell while West grew, so the total hides South's fall.",
                    next=[0, 1, 2],
                ),
            ]
        ]
        t = _ask(env, h, "How are we doing this month?", "", back=PANEL)
        c = PANEL + "&c=" + t
        _shoot(app, cookie, [("built-answer-420", c, 420), ("built-answer-390", c, 390)])
