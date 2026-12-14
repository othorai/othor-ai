# SPDX-License-Identifier: Apache-2.0
"""Previews of the two 0.52 changes the owner approved on 7 Dec 2026, on the real app shell (the
sample's 1 Nov night). Dev only:

    uv run pytest tests/ui/preview_052_scale_currency.py -s -p no:cacheprovider -o addopts=""

- 14: a forecast breach's finding panel: before, words in lakh and the chart in crore ('31 Aug ·
  ₹0.94 Cr'); after, one scale (the chart drawn in lakh, '31 Aug · ₹94.2 L').
- 16: the brief's breach item: its words and its card chart one group, in crore once any figure
  (its chart's included) reaches ₹1 Cr (owner, 7 Dec 2026, second decision).
  14 "before" is shot only with OTHOR_PREVIEW_BEFORE=1 (kept from the first shoot otherwise).
- 15: What's ahead on the brief after the company switches to dollars in Settings: before, the
  stored words in ₹ beside a $ bar; after, words, card and chart in $.

"Before" is today's code with the change switched off in this process only (the breach's group
scale, the make in the currency now). Into ~/Desktop/othor-preview/0.52-typed-numbers/."""

from __future__ import annotations

import os
import re
from pathlib import Path

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_brief_pdf import _brief_id
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_currency_floor import _set
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "0.52-typed-numbers"


def _breach(svc, cid, rid) -> str:
    from othor.engine.models import Finding

    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).all()
        return next(
            r.fingerprint
            for r in rows
            if r.detector == "forecast_breach" and (r.body.get("slots") or {}).get("unit") == "inr"
        )


def test_preview(night, monkeypatch) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    from othor.briefs import shown_issue, values

    env, h, cid, rid, svc = night
    fp = _breach(svc, cid, rid)
    bid = _brief_id(env, h)
    OUT.mkdir(parents=True, exist_ok=True)
    name, val = session_cookie(env).split("=", 1)
    real_group, real_words = values.breach_group, shown_issue.now_words

    def old_words(*a, currency=None, **kw):  # before: no make in the currency now
        return real_words(*a, **kw)

    with serve(env.app) as port, sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
        ctx.add_cookies(
            [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
        )
        pg = ctx.new_page()
        base = f"http://indigothread.{BASE}:{port}"

        def breach(tag: str) -> None:
            pg.goto(f"{base}/sweep", wait_until="networkidle")
            pg.locator(f'a[href^="/sweep/finding/{fp}"]').first.click()
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(600)
            pg.screenshot(path=str(OUT / f"14-finding-forecast-breach-one-scale-INR-{tag}.png"))

        if os.environ.get("OTHOR_PREVIEW_BEFORE") == "1":
            monkeypatch.setattr(values, "breach_group", lambda sl, top=None: None)
            breach("before")
            monkeypatch.setattr(values, "breach_group", real_group)
        breach("after")

        # 16: the brief's breach item under the group rule: words and its card chart in crore
        pg.goto(f"{base}/brief/{bid}", wait_until="networkidle")
        item = pg.locator('[id^="item-"]', has_text="above its forecast").first
        item.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        item.screenshot(path=str(OUT / "16-brief-forecast-breach-one-group-crore-INR-after.png"))
        assert "₹0.94 Cr" in item.inner_text() and "₹94.2 L" not in item.inner_text()

        assert _set(env, h, "currency", "USD").status_code == 200

        def ahead(tag: str) -> None:
            pg.goto(f"{base}/brief/{bid}", wait_until="networkidle")
            sec = pg.locator('section[aria-label="What\'s ahead"]').first
            sec.scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            sec.screenshot(
                path=str(OUT / f"15-brief-whats-ahead-after-currency-switch-USD-{tag}.png")
            )
            text = sec.inner_text()
            assert ("₹56" in text) == (tag == "before"), (tag, re.sub(r"\s+", " ", text)[:300])

        monkeypatch.setattr(shown_issue, "now_words", old_words)
        ahead("before")
        monkeypatch.setattr(shown_issue, "now_words", real_words)
        ahead("after")
        b.close()
