# SPDX-License-Identifier: Apache-2.0
"""Preview of 0.43.3's forecast breach item in the brief (brief rules 9) for the owner. Dev only:

    .venv/bin/python -m pytest tests/ui/preview_v0433_breach.py -s -p no:cacheprovider \
        -o addopts=""

STAGED: the sample's 1 Nov night has no forecast breach, so the Leadership issue's second item is
swapped (in this test's copy only) for a breach of Order value in the first week the night
forecast, its range and expected value the night's own forecast of record, its actual 69% above
the expected value as on indigodemo's 1 Dec brief. A third item is left without a chart to show
that a card with no chart has no chart area. Desktop 1440 into
~/Desktop/othor-preview/chat-0433-built/brief-forecast-breach.png."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.engine.finding_charts import dump
from othor.engine.models import Forecast
from othor.engine.sweep_charts import breach_range
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "chat-0433-built"


def test_preview_breach(night) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        fc = s.scalars(
            sa.select(Forecast)
            .where(Forecast.grain == "week", Forecast.lower80.is_not(None))
            .order_by(Forecast.metric != "order_value", Forecast.metric != "net_revenue")
            .order_by(Forecast.period)
        ).first()
        assert fc is not None and fc.lower80 and fc.upper80
        actual = Decimal(fc.point) * Decimal("1.69")
        f: dict[str, Any] = {
            "fingerprint": "staged",
            "metric": fc.metric,
            "slots": {
                "grain": "week",
                "period": fc.period.isoformat(),
                "actual": str(actual),
                "point": fc.point,
                "lower": fc.lower80,
                "upper": fc.upper80,
                "unit": "inr",
            },
        }
        issue = s.scalars(sa.select(BriefIssue).order_by(BriefIssue.date.desc())).first()
        assert issue is not None
        body = dict(issue.body)
        items = [dict(i) for i in body["items"]]
        from othor.web.ontology_view import run_data

        spec = run_data(s, svc.settings).spec
        chart = breach_range(f, spec)
        assert chart is not None
        items[1] = {
            **items[1],
            "detector": "forecast_breach",
            "label": "Forecast breach",
            "title": f"{spec['metrics'][fc.metric]['name']} came in 69% above its forecast for "
            f"the week of {fc.period.day} {fc.period:%b}",
            "chart": dump(chart),
            "rows": None,
        }
        if len(items) > 2:
            items[2] = {**items[2], "chart": None, "rows": None}
        body["items"] = items
        issue.body = body
        bid = issue.brief_id
        s.commit()
    OUT.mkdir(parents=True, exist_ok=True)
    name, val = session_cookie(env).split("=", 1)
    with serve(env.app) as port, sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        ctx.add_cookies(
            [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
        )
        pg = ctx.new_page()
        pg.goto(f"http://indigothread.{BASE}:{port}/brief/{bid}", wait_until="networkidle")
        el = pg.locator("#item-2")
        el.scroll_into_view_if_needed()
        box = pg.locator(".brief-items").first
        box.screenshot(path=str(OUT / "brief-forecast-breach.png"))
        b.close()
