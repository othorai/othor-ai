# SPDX-License-Identifier: Apache-2.0
"""Previews of 0.43.3's "On this page" by intelligence for the owner's check. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_v0433_scope.py -s -p no:cacheprovider \
        -o addopts=""

The sample's night of 1 Nov, no model (code answers, rule 4): a question about another page
(asked on Home, answered from Sweep, "From Sweep →"), one about this page (asked on Sweep), and a
general one (asked on Sweep, the page ignored). Desktop 1440 and phone 390 into
~/Desktop/othor-preview/chat-0433-built/."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from tests.ui.preview_v043_chat_ui import ROOT, Recorded, _ask
from tests.ui.preview_v0432_chat_panel import _shoot
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "chat-0433-built"
HOME = "/home?panel=othor&subject=ask"
SWEEP = "/sweep?panel=othor&subject=ask"


def test_preview_scope(night, monkeypatch) -> None:  # noqa: F811
    from othor.web.routes import othor_chat as routes
    from tests.ui import preview_v0432_chat_panel as base

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(base, "OUT", OUT)
    env, h, _cid, _rid, _svc = night
    rec = Recorded()
    monkeypatch.setattr(routes, "provider_for", lambda settings: rec)
    cookie: Any = tuple(session_cookie(env).split("=", 1))
    other = _ask(env, h, "What did Sweep find last night?", back=HOME)
    here = _ask(env, h, "Why did South fall?", back=SWEEP)
    general = _ask(env, h, "Why did net revenue fall in October?", back=SWEEP)
    with serve(env.app) as port:
        app = f"http://indigothread.{BASE}:{port}"
        _shoot(
            app,
            cookie,
            [
                ("22-scope-other-page", f"{HOME}&c={other}", 1440),
                ("22-scope-other-page-phone", f"{HOME}&c={other}", 390),
                ("22-scope-this-page", f"{SWEEP}&c={here}", 1440),
                ("22-scope-general", f"{SWEEP}&c={general}", 1440),
                ("22-new-chat-no-checkbox", SWEEP, 1440),
            ],
        )
