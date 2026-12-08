# SPDX-License-Identifier: Apache-2.0
"""Previews of Chat 2.0 part 3 (0.43, layout and history) for the owner's design check. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_v043_chat_ui.py -s -p no:cacheprovider \
        -o addopts=""

The sample's night of 1 Nov. Guided answers run on the real turn loop with recorded model output
(`Recorded`: a fixed list of `chat_turn` steps, never a live model); with the list empty the
loop has no model and code answers (rule 4). The draft is the "not available yet" reply's real
draft, applied in place; the progress lines are a turn's placeholder staged mid-run. Desktop
(1440) and phone (390) into ~/Desktop/othor-preview/chat-2-built/."""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import sqlalchemy as sa

from othor.ai.gateway import ProviderReply
from othor.core.tenancy import tenant_scope
from othor.setup.models import ChatMessage
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "chat-2-built"
ROOT = Path(__file__).resolve().parents[2]


class Recorded:
    """Recorded `chat_turn` outputs, one per model step; no model once they run out."""

    name = "recorded"

    def __init__(self) -> None:
        self.outs: list[dict[str, Any]] = []

    @property
    def configured(self) -> bool:
        return bool(self.outs)

    def call(self, system: Any, messages: Any, schema: Any, max_tokens: int = 0) -> Any:
        return ProviderReply(json.dumps(self.outs.pop(0)), "recorded", 1, 1)


def step(**kw: Any) -> dict[str, Any]:
    base = {"step": "", "tool": "", "args_json": "{}", "lead": "", "story": "", "question": ""}
    return {**base, "choices": [], "missing": "", "next": [], **kw}


def _ask(env: Any, h: str, q: str, c: str = "", back: str = "/ask") -> str:
    data = {"subject": "ask", "text": q, "back": back, **({"c": c} if c else {})}
    r = _post(env, h, "/othor/reply", data, follow_redirects=False)
    return parse_qs(urlsplit(r.headers["location"]).query)["c"][0]


def _age(env: Any, svc: Any, cid: Any, c: str, days: int, hour: int) -> None:
    at = (env.clock.t - dt.timedelta(days=days)).replace(hour=hour, minute=20)
    with svc.sf() as s, tenant_scope(cid):
        for i, m in enumerate(
            s.scalars(
                sa.select(ChatMessage)
                .where(ChatMessage.thread_id == uuid.UUID(c))
                .order_by(ChatMessage.created_at)
            )
        ):
            m.created_at = at + dt.timedelta(seconds=i)
        s.commit()


def _shoot(
    app: str,
    cookie: tuple[str, str],
    shots: list[tuple[str, str, str, bool]],
    widths: tuple[int, ...] = (1440, 390),
) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for width in widths:
            tag = "" if width == 1440 else "-phone"
            ctx = b.new_context(viewport={"width": width, "height": 900}, device_scale_factor=2)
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
            for name, path, click, folded in shots:
                if width != 1440 and name.startswith("05-"):
                    continue  # the strip is a desktop state
                pg.goto(app + "/ask", wait_until="networkidle")
                pg.evaluate(f"localStorage.setItem('othor.ask.folded', '{'1' if folded else '0'}')")
                pg.goto(app + path, wait_until="networkidle")
                if click == "top":  # the answer's start, not the conversation's end
                    pg.evaluate(
                        "document.querySelectorAll('.ask-scroll').forEach(e => e.scrollTop = 0)"
                    )
                elif click and width != 1440:
                    pg.click(click)
                pg.wait_for_timeout(400)
                wide = pg.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                assert wide <= 0, (name, width, wide)
                pg.screenshot(path=str(OUT / f"{name}{tag}.png"))
            ctx.close()
        b.close()


def test_preview_chat_ui(night, monkeypatch) -> None:  # noqa: F811
    from othor.web.routes import othor_chat as routes

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    env, h, cid, _rid, svc = night
    rec = Recorded()
    monkeypatch.setattr(routes, "provider_for", lambda settings: rec)
    cookie = tuple(session_cookie(env).split("=", 1))
    with serve(env.app) as port:
        app = f"http://indigothread.{BASE}:{port}"
        _shoot(app, cookie, [("01-first-time", "/ask", "", False)])  # type: ignore[arg-type]
        rec.outs = [
            step(step="tool", tool="findings", args_json='{"limit": 3}'),
            step(
                step="answer",
                lead="Here is what Sweep found in last night's run, the most costly at the top.",
                next=[0, 1],
            ),
        ]
        first = _ask(env, h, "What did Sweep find last night?")
        _shoot(app, cookie, [("02-first-question", f"/ask?c={first}", "", False)])  # type: ignore[arg-type]
        # a guided answer on the page: lead with its figures filled by code, the story, the
        # evidence table and chart, How this was worked out, Next
        rec.outs = [
            step(step="tool", tool="why_changed", args_json='{"metric": "net_revenue"}'),
            step(
                step="answer",
                lead="Net revenue was **{n1}** in October, {n2} on September.",
                story="South fell while West grew, so the drop sits with South's accounts.",
                next=[0, 1, 2],
            ),
        ]
        guided = _ask(env, h, "Why did net revenue fall?")
        # not available yet, with its draft: one on the page (waiting, then applied), one in
        # the quick panel
        ny = step(
            step="tool",
            tool="breakdown",
            args_json=json.dumps(
                {
                    "metric": "net_revenue",
                    "by": "product family",
                    "period": "2026-07",
                    "until": "2026-09",
                }
            ),
        )
        rec.outs = [dict(ny)]
        drafted = _ask(env, h, "Show revenue by product family for Q3")
        rec.outs = [dict(ny)]
        panel_ny = _ask(
            env, h, "Net revenue by product family?", back="/sweep?panel=othor&subject=ask"
        )
        _shoot(
            app,
            cookie,  # type: ignore[arg-type]
            [
                ("11-guided-answer", f"/ask?c={guided}", "top", False),
                ("11b-guided-answer-end", f"/ask?c={guided}", "", False),
                ("12-draft-waiting", f"/ask?c={drafted}", "", False),
                ("14-not-yet-panel", f"/sweep?panel=othor&subject=ask&c={panel_ny}", "", False),
            ],
        )
        page = env.client.get(h + f"/ask?c={drafted}").text
        got = re.search(r'name="message" value="([0-9a-f-]+)"', page)
        assert got is not None
        back = f"/ask?c={drafted}"
        _post(env, h, "/othor/turn/apply", {"message": got.group(1), "back": back, "c": drafted})
        # progress lines: a turn's placeholder mid-run (staged)
        from othor.chat import turn as T
        from othor.setup.models import ChatThread

        with svc.sf() as s, tenant_scope(cid):
            t = s.get(ChatThread, uuid.UUID(guided))
            s.add(ChatMessage(thread_id=t.id, role="user", text="And West? Which accounts grew?"))
            s.flush()
            s.add(
                ChatMessage(
                    thread_id=t.id,
                    role="ai",
                    text="",
                    proposal={
                        "kind": "pending",
                        "question": "And West? Which accounts grew?",
                        "progress": [
                            list(T.READING),
                            [
                                "Looking at Net revenue by customer…",
                                "Looked at Net revenue by customer",
                            ],
                        ],
                        "started": env.clock.t.isoformat(),
                    },
                )
            )
            s.commit()
        _shoot(
            app,
            cookie,  # type: ignore[arg-type]
            [
                ("13-draft-applied", f"/ask?c={drafted}", "", False),
                ("15-progress-lines", f"/ask?c={guided}", "", False),
                ("16-progress-panel", f"/sweep?panel=othor&subject=ask&c={guided}", "", False),
            ],
        )
        # back to code's answers (no model) for the history screens below
        brief = _ask(env, h, "What does today's brief say?")
        health = _ask(env, h, "How healthy is everything?")
        numbers = _ask(env, h, "How are my numbers doing?")
        _age(env, svc, cid, brief, 1, 12)
        _age(env, svc, cid, health, 4, 9)
        _age(env, svc, cid, numbers, 6, 17)
        tok = env.csrf(h + "/ask")
        gone = _ask(env, h, "Which customers paid late?")
        env.client.post(h + f"/ask/{gone}/delete", data={"csrf": tok}, follow_redirects=False)
        _shoot(
            app,
            cookie,  # type: ignore[arg-type]
            [
                ("03-returning", "/ask", "", False),
                ("04-past-read-only", f"/ask?c={brief}", "", False),
                ("05-folded", f"/ask?c={first}", "", True),
                (
                    "06-quick-panel-conversation",
                    f"/sweep?panel=othor&subject=ask&c={first}",
                    "",
                    False,
                ),
                ("07-quick-panel-fresh", "/home?panel=othor&subject=ask", "", False),
                ("08-history-sheet", f"/ask?c={first}", "[data-ask-history]", False),
                ("09-deleted-undo", f"/ask?deleted={gone}", "", False),
                ("10-search", "/ask?q=brief", "", False),
            ],
        )
