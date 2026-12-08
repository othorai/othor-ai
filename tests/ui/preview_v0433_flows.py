# SPDX-License-Identifier: Apache-2.0
"""Previews of 0.43.3's restyle of the other Othor AI flows (owner, 1 Dec 2026: today's
structure, the side panel's look; designs chat-premium 21-*-after). Dev only:

    .venv/bin/python -m pytest tests/ui/preview_v0433_flows.py -s -p no:cacheprovider \\
        -o addopts=""

Onboarding's Fix with Othor AI (a draft with today's value), the Conflict, the setup Decision
with Othor AI's suggestion (a fake gateway's answer, checked by code); on the sample's 1 Nov
night: Change with Othor AI (the rebates draft, as preview_v032_chat13_bm24), To review, Home's
Suggested row, About this proposal and Questions for you. Desktop (1440) and phone (390) into
~/Desktop/othor-preview/chat-0433-built/ as 21-<flow>-built[-phone].png."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from othor.core.tenancy import tenant_scope
from tests.fixtures import board_states as bs
from tests.ui.preview_v026_onboarding import _conflict
from tests.ui.preview_v032_chat13_bm24 import _serve
from tests.web.board_worlds import PREPS, apply, setup_world  # noqa: F401
from tests.web.conftest import env  # noqa: F401
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "chat-0433-built"
ROOT = Path(__file__).resolve().parents[2]


def _shoot(app: str, cookies: list[dict[str, str]], shots: list[tuple[str, str, str]]) -> None:
    """(name, path, what to show): "" the viewport, else a selector to crop to."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width, tag in ((1440, ""), (390, "-phone")):
            ctx = b.new_context(viewport={"width": width, "height": 960}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            for name, path, at in shots:
                pg.goto(app + path, wait_until="networkidle")
                pg.wait_for_timeout(900)  # the lazy values arrive
                wide = pg.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                assert wide <= 0, (name, width, wide)
                if at:
                    pg.locator(at).first.screenshot(path=str(OUT / f"{name}{tag}.png"))
                else:
                    pg.screenshot(path=str(OUT / f"{name}{tag}.png"))
            assert not errors, errors
            ctx.close()
        b.close()


def _css() -> None:
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    OUT.mkdir(parents=True, exist_ok=True)


@pytest.mark.parametrize("sid", ["2nd", "2n"])
def test_preview_onboarding(sid: str, request: pytest.FixtureRequest) -> None:
    _css()
    st = bs.STATES[sid]
    w = request.getfixturevalue("setup_world")
    values = apply(st, w)
    path = _conflict(w) if sid == "2n" else bs.fill(st.path, values)
    name = "21-onboarding-conflict-built" if sid == "2n" else "21-onboarding-fix-built"
    with _serve(w.env.app, w.env.client) as (app, cookies):
        _shoot(app, cookies, [(name, path, "")])


def test_preview_decision(setup_world) -> None:  # noqa: F811
    from othor.setup import decision_suggest as ds
    from othor.web import setup_view as v
    from tests.web.test_decision_suggest import FakeGateway

    _css()
    w = setup_world
    PREPS["metrics_drafted"](w)
    gw = FakeGateway(
        {"choice": "source", "why": "Your business message says net revenue excludes GST."}
    )
    ds.suggest_all(w.svc.sf, gw, w.cid)
    with _serve(w.env.app, w.env.client) as (app, cookies):
        _shoot(app, cookies, [("21-onboarding-decision-built", v.decision_url("net_revenue"), "")])


def _rebates_draft(svc: Any, cid: Any) -> None:
    """The chat's own two changes (a fake model's, checked and computed by code)."""
    from othor.chat import changes as cc
    from othor.chat import service as chat
    from othor.core.models import Company
    from tests.fixtures.sample_company.ontology import T, m, op
    from tests.unit.ontology.test_level_paths import GW
    from tests.web.test_level_up_web import LINE, _without_rebates

    _without_rebates(svc, cid)
    changes = [
        {
            "op": "put",
            "type": "metric",
            "key": "rebates",
            "body_json": json.dumps(
                {
                    "name": "Rebates",
                    "table": T("erp_db", "erp_db", "cost_ledger"),
                    "measure": {"agg": "sum", "expr": {"col": "amount"}},
                    "date": "entry_date",
                    "filters": [op("=", {"col": "account_code"}, {"lit": 4410})],
                    "listed": False,
                }
            ),
        },
        {
            "op": "put",
            "type": "metric",
            "key": "net_revenue",
            "body_json": json.dumps(
                {
                    "formula": op(
                        "-",
                        op("-", m("invoiced_value", "zero"), m("credit_note_value", "zero")),
                        m("rebates", "zero"),
                    ),
                    "description": "Invoiced value minus credit notes and rebates",
                }
            ),
        },
    ]
    with svc.sf() as s, tenant_scope(cid):
        co = s.get(Company, cid)
        t = chat.thread(s, "ontology:metric:net_revenue")
        cc.draft(
            s,
            GW(
                {
                    "changes": changes,
                    "reply": "I'll add Rebates and take it off net revenue.",
                    "clarify": None,
                }
            ),
            co,
            t,
            LINE,
            actor="test",
            today=dt.date(2026, 11, 1),
        )
        s.commit()


def test_preview_night_flows(night) -> None:  # noqa: F811
    from othor.ontology import size_numbers

    _css()
    env_, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        rows = size_numbers.open_rows(s)
        pid = str(rows[0].id) if rows else ""
    with _serve(env_.app, env_.client) as (app, cookies):
        shots = [
            ("21-bm-proposals-built", "/ontology", ""),
            ("21-home-suggested-row-built", "/home", "#suggested"),
            ("21-home-questions-built", "/home?panel=othor&subject=questions", ""),
        ]
        if pid:
            shots.append(
                ("21-home-suggested-built", f"/home?panel=othor&subject=proposal:{pid}", "")
            )
        _shoot(app, cookies, shots)
        _rebates_draft(svc, cid)
        _shoot(
            app,
            cookies,
            [
                (
                    "21-bm-tell-othor-built",
                    "/ontology?panel=othor&subject=ontology:metric:net_revenue",
                    "",
                )
            ],
        )
    print("previews in", OUT)
