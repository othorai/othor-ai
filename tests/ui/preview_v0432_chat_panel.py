# SPDX-License-Identifier: Apache-2.0
"""Previews of 0.43.2's side-panel chat for the owner's design check against chat-premium/20-*
and 19-panel-*. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_v0432_chat_panel.py -s -p no:cacheprovider \
        -o addopts=""

The sample's night of 1 Nov over Sweep. Guided answers run on the real turn loop with recorded
`chat_turn` steps (never a live model); the short replies (adding someone to a brief, contact
details) are code's. Desktop 1440 and phone 390 into ~/Desktop/othor-preview/chat-0432-built/."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from othor.core.tenancy import tenant_scope
from othor.setup.models import ChatMessage, ChatThread
from tests.ui.preview_v043_chat_ui import ROOT, Recorded, _age, _ask, step
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "chat-0432-built"
PANEL = "/sweep?panel=othor&subject=ask"


def _shoot(app: str, cookie: tuple[str, str], shots: list[tuple[str, str, int]]) -> None:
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
            # the whole conversation, top first (the panel scrolls; the shot shows all of it)
            pg.evaluate(
                "document.querySelectorAll('#othor-chat .panel-body').forEach(e => {"
                " e.style.overflow = 'visible'; e.style.flex = 'none'; });"
                "const a = document.getElementById('othor-chat');"
                "if (a) { a.style.position = 'absolute'; a.style.bottom = 'auto';"
                " a.style.minHeight = '100vh'; }"
            )
            h = pg.evaluate(
                "Math.max(960, (document.getElementById('othor-chat')||document.body).scrollHeight)"
            )
            pg.set_viewport_size({"width": width, "height": int(h)})
            pg.wait_for_timeout(200)
            wide = pg.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            assert wide <= 0, (name, width, wide)
            pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            ctx.close()
        b.close()


def test_preview_chat_panel(night, monkeypatch) -> None:  # noqa: F811
    from othor.web.routes import othor_chat as routes

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    env, h, cid, _rid, svc = night
    rec = Recorded()
    monkeypatch.setattr(routes, "provider_for", lambda settings: rec)
    cookie: Any = tuple(session_cookie(env).split("=", 1))
    with serve(env.app) as port:
        app = f"http://indigothread.{BASE}:{port}"
        _shoot(app, cookie, [("19-very-first", PANEL, 1440), ("19-very-first-phone", PANEL, 390)])

        def ask(q: str, outs: list[dict[str, Any]], c: str = "") -> str:
            rec.outs = [dict(x) for x in outs]
            return _ask(env, h, q, c, back=PANEL)

        older = ask("update on numbers", [])
        _age(env, svc, cid, older, 12, 19)
        first = ask(
            "What should I look at first today?",
            [
                step(step="tool", tool="findings", args_json='{"limit": 3}'),
                step(step="tool", tool="big_picture", args_json="{}"),
                step(
                    step="answer",
                    lead="Start with what Sweep ranked first, then the rest in order.",
                    story="The order follows what's at stake in each finding.",
                    next=[0, 1],
                ),
            ],
        )
        ask(
            "What happened in South?",
            [
                step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
                step(
                    step="answer",
                    lead="Net revenue was **{n1}** in October, {n2} on September.",
                    story="South fell while West grew, so the total hides South's fall.",
                    next=[0, 1],
                ),
            ],
            first,
        )
        weekly = ask(
            "Collections in the week of 19 Oct: should I worry?",
            [
                step(
                    step="tool",
                    tool="why_changed",
                    args_json='{"metric": "collections", "period": "2026-10-19"}',
                ),
                step(
                    step="tool",
                    tool="why_changed",
                    args_json='{"metric": "collections", "period": "2026-10-19"}',
                ),
                step(step="answer", lead="Collections were **{n1}** in that week.", next=[0]),
            ],
        )
        goal = ask(
            "Set a goal: net revenue at least ₹5 Cr every month",
            [
                step(
                    step="tool",
                    tool="draft_goal",
                    args_json=json.dumps(
                        {
                            "metric": "net_revenue",
                            "target": "₹5 Cr",
                            "period": "month",
                            "said": "Set a goal: net revenue at least ₹5 Cr every month",
                        }
                    ),
                )
            ],
        )
        region = ask(
            "How did net revenue in October compare with September, by product family?",
            [
                step(
                    step="tool",
                    tool="breakdown",
                    args_json=json.dumps(
                        {
                            "metric": "net_revenue",
                            "by": "product family",
                            "period": "2026-09",
                            "until": "2026-10",
                        }
                    ),
                )
            ],
        )
        quiet = ask(
            "What did Sweep find last night: what's behind it?",
            [
                step(step="tool", tool="findings", args_json='{"limit": 5}'),
                step(
                    step="answer", lead="Here is what Sweep found, the most costly first.", next=[0]
                ),
            ],
        )
        brief = ask("How do I add someone to a brief?", [])
        phone = ask("Give me the phone numbers of these customers so I can call them", [], quiet)
        # a turn mid-run: the one working line and Stop
        with svc.sf() as s, tenant_scope(cid):
            t = s.get(ChatThread, uuid.UUID(region))
            s.add(ChatMessage(thread_id=t.id, role="user", text="And by region?"))
            s.flush()
            s.add(
                ChatMessage(
                    thread_id=t.id,
                    role="ai",
                    text="",
                    proposal={
                        "kind": "pending",
                        "question": "And by region?",
                        "progress": [["Looking at Net revenue by region…", "Looked"]],
                        "started": env.clock.t.isoformat(),
                    },
                )
            )
            s.commit()
        c = PANEL + "&c="
        shots = [
            ("20-01-new-chat", PANEL, 1440),
            ("20-02-look-at-first", c + first, 1440),
            ("20-03-weekly-question", c + weekly, 1440),
            ("20-04-monthly-goal", c + goal, 1440),
            ("20-05-not-split-yet-and-working", c + region, 1440),
            ("20-06-what-sweep-found-then-phone", c + quiet, 1440),
            ("20-07-add-to-brief", c + brief, 1440),
            ("20-09-update-on-numbers-older", c + older, 1440),
            ("20-10-recent", PANEL + "&recent=1", 1440),
            ("19-phone", c + first, 390),
            ("19-phone-history", PANEL + "&recent=1", 390),
        ]
        assert phone == quiet
        _shoot(app, cookie, shots)
