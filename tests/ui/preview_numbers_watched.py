# SPDX-License-Identifier: Apache-2.0
"""Preview (owner, 17 Dec 2026): What you use with Numbers watched, on the sample's 1 Nov night.
Dev only, run by hand (needs the sample databases):

    .venv/bin/python -m pytest tests/ui/preview_numbers_watched.py -s -p no:cacheprovider \\
        -o addopts=""

Writes ~/Desktop/othor-preview/numbers-watched-2026-12-17/."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import system_scope
from tests.ui.preview_v033_what_to_do import _serve
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "numbers-watched-2026-12-17"


def _plan(svc, **values) -> None:
    with svc.sf() as s, system_scope("preview"):
        c = s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()
        for k, v in values.items():
            setattr(c, k, v)
        s.commit()


def test_preview_numbers_watched(night) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    env, _h, _cid, _rid, svc = night
    object.__setattr__(svc.settings, "billing", "plans")
    end = dt.datetime(2026, 11, 14, tzinfo=dt.UTC)
    states = [
        (
            "01-trial-scale-100",
            {"plan": "scale", "plan_numbers": 100, "plan_until": end, "trial_ends_at": end},
        ),
        (
            "02-growth-400",
            {
                "plan": "growth",
                "plan_numbers": 400,
                "plan_until": None,
                "trial_ends_at": None,
                "plan_cycle": "yearly",
            },
        ),
        (
            "03-free",
            {"plan": "free", "plan_numbers": 20, "plan_until": None, "trial_ends_at": None},
        ),
        (
            "05-growth-100-outgrown",
            {
                "plan": "growth",
                "plan_numbers": 100,
                "plan_until": None,
                "trial_ends_at": None,
                "plan_cycle": "yearly",
            },
        ),
        ("04-enterprise", {"plan": "enterprise", "plan_numbers": None, "plan_until": None}),
    ]
    with _serve(env.app, env.client) as (app, cookies), sync_playwright() as pw:
        br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width, tag in ((1440, ""), (390, "-phone")):
            ctx = br.new_context(viewport={"width": width, "height": 900}, device_scale_factor=2)
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            for name, values in states:
                _plan(svc, **values)
                pg.goto(app + "/billing", wait_until="networkidle")
                pg.screenshot(path=str(OUT / f"{name}{tag}.png"))
                if name.startswith("01") and not tag:
                    pg.locator(".plan-suggest a").last.click()
                    pg.wait_for_timeout(800)
                    pg.screenshot(path=str(OUT / "06-suggested-clicked.png"), full_page=True)
                    pg.goto(
                        app + "/billing?size=10000&pick=growth#choose", wait_until="networkidle"
                    )
                    pg.screenshot(path=str(OUT / "07-10000.png"), full_page=True)
                    pg.goto(app + "/billing?size=10001#choose", wait_until="networkidle")
                    pg.screenshot(path=str(OUT / "08-more-than-10000.png"), full_page=True)
                print(
                    name,
                    pg.locator('section[aria-label="What you use"] .section-row')
                    .first.inner_text()
                    .replace("\n", " · "),
                )
            assert not errors, errors
            ctx.close()
        br.close()
