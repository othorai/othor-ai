# SPDX-License-Identifier: Apache-2.0
"""Release 0.42's changed screens as built on release-042, for the owner's review (27 Nov 2026).
Dev only, run by hand (needs the sample sources of `make dev`, read only):

    .venv/bin/python -m pytest tests/ui/preview_v042_release.py -s -p no:cacheprovider \
        -p no:xdist -o addopts=""

The sample's 1 Nov night, served for real to a headless Chromium. Each changed page at 1440 and
390 px into ~/Desktop/othor-preview/v0.42/release-042/, with each page's width at 390 printed
(the page must be 390 wide, never wider); the Business Model's version chip before and after a
Good when saved in place; and, with OTHOR_PREVIEW_SHOT=1, What's new 0.42's cover shot (the
document's change list, the sample in USD and New York time, as the site's screenshots are).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from othor.core.tenancy import system_scope, tenant_scope
from tests.ui.preview_v032_chat13_bm24 import _serve
from tests.ui.preview_v042_bm_document import _entry, _ref, _set
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "v0.42" / "release-042"
SHOT = os.environ.get("OTHOR_PREVIEW_SHOT") == "1"
SHOT_TO = Path(__file__).resolve().parents[2] / "othor_site/static/site/news/shots/bm-document.webp"


def _usd_edit(md: str) -> str:
    """The owner's edits, in words that read the same in any currency."""
    md = _set(md, _ref(md, "DSO under 45 days"), "Target", "at most 42 days")
    md = _set(md, _ref(md, "Export share"), "Good when", "between 35% and 45%")
    md = _set(md, _ref(md, "Returns rate"), "Broken down by", "Plant, Customer")
    md = _set(md, _ref(md, "Aditya Naik"), "Owns", "Dispatch time, Coimbatore, Returns rate")
    md = md.replace(_entry(md, _ref(md, "Skarfab paused orders until 1 Dec (EU audit)")), "")
    return md.replace(
        "## 9 · Watches",
        "### W9 · Sample dispatch\n- Means: A dispatch with an item code ending in “-S”, sent "
        "free, never invoiced\n\n## 9 · Watches",
    )


def _cover(app: str, cookies: list[dict[str, str]], svc: Any, cid: Any, env: Any, h: str) -> None:
    from io import BytesIO

    from PIL import Image
    from playwright.sync_api import sync_playwright

    from othor.core.models import Company

    with svc.sf() as s, system_scope("preview"):
        co = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        co.currency, co.timezone = "USD", "America/New_York"
        s.commit()
    md = env.client.get(h + "/ontology/document.md").text
    f = OUT / "Business Model (edited).md"
    f.write_text(_usd_edit(md))
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        ctx = br.new_context(viewport={"width": 1024, "height": 1100}, device_scale_factor=2)
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        pg.goto(app + "/ontology?panel=document", wait_until="networkidle")
        pg.set_input_files("#bm-file", str(f))
        pg.wait_for_selector("text=to apply", timeout=60000)
        pg.evaluate("() => document.activeElement && document.activeElement.blur()")
        pg.wait_for_timeout(500)
        box = pg.locator("aside.panel").first.bounding_box()
        # down to the last row of the list, not the panel's empty foot
        last = pg.evaluate(
            """() => { const b = [...document.querySelectorAll('aside.panel input[type=checkbox]')]
                .map(e => e.closest('[class]').parentElement.getBoundingClientRect().bottom);
                return Math.max(...b); }"""
        )
        height = min(box["height"], last - box["y"] + 24)
        clip = {"x": box["x"], "y": box["y"], "width": box["width"], "height": height}
        img = Image.open(BytesIO(pg.screenshot(clip=clip))).convert("RGB")
        img.save(SHOT_TO, "WEBP", quality=88, method=6)
        img.save(OUT / "cover-shot.png")
        print(SHOT_TO, img.size)
        br.close()


def _pages(svc: Any, cid: Any, env: Any, h: str) -> list[tuple[str, str]]:
    from othor.briefs.models import Brief
    from othor.engine.models import Finding

    with svc.sf() as s, tenant_scope(cid):
        bid = s.scalars(sa.select(Brief.id)).first()
        fp = s.scalars(
            sa.select(Finding.fingerprint).where(Finding.detector == "broken_relationship")
        ).first()
    page = env.client.get(h + f"/brief/{bid}").text
    shared = re.search(r'href="(/brief/[^"]+/shared\?[^"]*)"', page)
    ro = shared.group(1).replace("&amp;", "&") if shared else f"/brief/{bid}/shared"
    pages = [
        ("brief", f"/brief/{bid}"),
        ("brief-full", f"/brief/{bid}?view=full"),
        ("brief-share", f"/brief/{bid}?panel=share"),
        ("brief-readonly", ro),
        ("sweep", "/sweep"),
        ("sweep-smaller", "/sweep/smaller"),
        ("ontology-review", "/ontology"),
        ("ontology-business", "/ontology?tab=business"),
        ("ontology-document", "/ontology?panel=document"),
        ("forecasts", "/forecasts"),
    ]
    if fp:
        pages.append(("finding-freight", f"/sweep/finding/{fp}"))
        pages.append(("finding-freight-history", f"/sweep/finding/{fp}?tab=history"))
    return pages


def _shoot(app: str, cookies: list[dict[str, str]], pages: list[tuple[str, str]]) -> None:
    from playwright.sync_api import sync_playwright

    widths: dict[str, int] = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width in (1440, 390):
            ctx = br.new_context(viewport={"width": width, "height": 900}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            for name, path in pages:
                r = pg.goto(app + path, wait_until="networkidle")
                pg.wait_for_timeout(300)
                sw = pg.evaluate("document.documentElement.scrollWidth")
                widths[f"{name}@{width}"] = sw
                print(name, width, "status", r.status if r else None, "scrollWidth", sw)
                pg.screenshot(path=str(OUT / f"{name}-{width}.png"), full_page=True)
            if width == 1440:  # the version chip follows Good when, in place
                pg.goto(app + "/ontology?metric=dispatch_time", wait_until="networkidle")
                before = pg.locator("#bm-version").inner_text()
                pg.evaluate(
                    """() => { const f = document.querySelector(
                      'form[action="/ontology/metric/dispatch_time/direction"]');
                      const s = f.querySelector('[name=good_when]'); s.value = 'down';
                      f.requestSubmit(); }"""
                )
                pg.wait_for_timeout(1500)
                after = pg.locator("#bm-version").inner_text()
                print("version chip:", before, "→", after, "url", pg.url)
                pg.screenshot(path=str(OUT / f"ontology-chip-after-{width}.png"))
            assert not errors, errors
            ctx.close()
        br.close()
    wide = {k: v for k, v in widths.items() if k.endswith("@390") and v > 390}
    print("pages wider than 390:", wide or "none")


def test_preview_v042_release(night) -> None:  # noqa: F811
    env, h, cid, _rid, svc = night
    OUT.mkdir(parents=True, exist_ok=True)
    with _serve(env.app, env.client) as (app, cookies):
        if SHOT:
            _cover(app, cookies, svc, cid, env, h)
            return
        _shoot(app, cookies, _pages(svc, cid, env, h))
