# SPDX-License-Identifier: Apache-2.0
"""Preview (owner, 17 Dec 2026): the plans hidden until "See all plans", and their spacing.
Run by hand: pytest tests/ui/preview_plans_fold.py
(shots to ~/Desktop/othor-preview/plans-fold-2026-12-17/)."""

from __future__ import annotations

from pathlib import Path

from tests.ui.preview_v033_what_to_do import _serve
from tests.web.conftest import signup
from tests.web.test_plan_billing import _env

OUT = Path.home() / "Desktop/othor-preview/plans-fold-2026-12-17"


def test_preview_plans_fold(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    with _env(tmp_path) as env:
        signup(env)
        with _serve(env.app, env.client) as (app, cookies), sync_playwright() as pw:
            br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            for width, tag in ((1440, ""), (390, "-phone")):
                ctx = br.new_context(
                    viewport={"width": width, "height": 900}, device_scale_factor=2
                )
                ctx.add_cookies(cookies)  # type: ignore[arg-type]
                pg = ctx.new_page()
                errors: list[str] = []
                pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                pg.goto(app + "/billing", wait_until="networkidle")
                assert not pg.locator("#choose").is_visible()
                pg.screenshot(path=str(OUT / f"01-folded{tag}.png"), full_page=True)
                pg.get_by_role("link", name="See all plans").first.click()
                pg.wait_for_timeout(600)
                assert pg.locator("#choose").is_visible()
                pg.screenshot(path=str(OUT / f"02-opened{tag}.png"), full_page=True)
                pg.locator("#choose").screenshot(path=str(OUT / f"03-choose{tag}.png"))
                pg.goto(app + "/home", wait_until="networkidle")
                pg.goto(app + "/billing#choose", wait_until="networkidle")
                pg.wait_for_timeout(300)
                assert pg.locator("#choose").is_visible()
                assert not errors, errors
                ctx.close()
            br.close()
