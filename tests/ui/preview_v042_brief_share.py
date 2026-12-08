# SPDX-License-Identifier: Apache-2.0
"""0.42 · Share from the brief's ⋯ menu (docs/plans/brief-share.md): every state of the Share
panel, the brief card's ⋯ and the phone top bar, from the real app on the 1 Nov night. Dev only,
run by hand (needs `make dev && make seed`):

    .venv/bin/python -m pytest tests/ui/preview_v042_brief_share.py -s -p no:cacheprovider \\
        -p no:xdist -o addopts=""

Writes ~/Desktop/othor-preview/v0.42/brief-share/ (1440 and 390 px). Each state is made by the
app's own routes (posted with the test client), then opened in a browser; the first test also
drives Share in the browser to check it opens and adds in place, with no reload."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from othor.briefs import service
from othor.briefs.models import Brief
from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from othor.jobs.runner import WorkerContext, run_pending
from othor.mail import delivery
from tests.ui.preview_v032_chat13_bm24 import _serve
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "v0.42" / "brief-share"
LAUNCH = ["--host-resolver-rules=MAP *.localhost 127.0.0.1"]
SIX = dt.datetime(2026, 11, 1, 0, 30, tzinfo=dt.UTC)  # 6:00 AM IST
PRIYA = "priya@indigothread.example"
SIZES = ((1440, 900, ""), (390, 844, "-phone"))

# where the brief page's top bar ends at 390 px: the ⋯ button's right edge and the page width
MEASURE = """() => {
  const more = document.querySelector('#app-actions .top-more > summary');
  const r = more ? more.getBoundingClientRect() : null;
  return {
    more_right: r ? Math.round(r.right) : null,
    more_visible: r ? r.right <= window.innerWidth && r.left >= 0 : null,
    viewport: window.innerWidth,
    scroll_width: document.documentElement.scrollWidth,
  };
}"""


def _bid(svc, cid):  # type: ignore[no-untyped-def]
    with svc.sf() as s, tenant_scope(cid):
        return s.scalars(sa.select(Brief.id).where(Brief.is_default.is_(True))).one()


def _post(env, h, path, data=None) -> Any:  # type: ignore[no-untyped-def]
    tok = env.csrf(h + "/brief")
    r = env.client.post(h + path, data={"csrf": tok, **(data or {})}, follow_redirects=False)
    return r.headers.get("location", "")


def _jobs(svc) -> None:  # type: ignore[no-untyped-def]
    run_pending(WorkerContext(svc.settings, svc.sf, svc.key, clock=svc.clock, relay=svc.relay))


def _shoot(app, cookies, shots, open_menu: str | None = None) -> None:  # type: ignore[no-untyped-def]
    """shots: [(name, path)]; open_menu: a selector clicked first (a ⋯ menu)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        br = pw.chromium.launch(args=LAUNCH)
        for width, height, tag in SIZES:
            ctx = br.new_context(viewport={"width": width, "height": height}, device_scale_factor=2)
            ctx.add_cookies(cookies)
            pg = ctx.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            for name, path in shots:
                pg.goto(app + path, wait_until="networkidle")
                if open_menu:
                    pg.click(open_menu)
                pg.wait_for_timeout(350)
                pg.screenshot(path=str(OUT / f"{name}{tag}.png"))
            assert not errors, errors
            ctx.close()
        br.close()


def test_phone_top_bar(night) -> None:  # noqa: F811
    """The plan's open question 5: the brief page's ⋯ stays on a 390 px screen (it ran past the
    edge before 0.42: right edge 406 px, the page 406 px wide)."""
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    env, _h, cid, _rid, svc = night
    bid = _bid(svc, cid)
    with _serve(env.app, env.client) as (app, cookies), sync_playwright() as pw:
        br = pw.chromium.launch(args=LAUNCH)
        ctx = br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        pg.goto(app + f"/brief/{bid}", wait_until="networkidle")
        got = pg.evaluate(MEASURE)
        print("390 px top bar:", got)
        assert got["more_visible"] and got["scroll_width"] <= 390, got
        pg.screenshot(path=str(OUT / "00-top-bar-phone.png"))
        ctx.close()


def test_share_in_place_in_a_browser(night) -> None:  # noqa: F811
    """⋯ → Share opens the panel with no reload; Add posts in place, the toast and the New row
    come back in the panel, the page never reloads."""
    from playwright.sync_api import sync_playwright

    env, _h, cid, _rid, svc = night
    bid = _bid(svc, cid)
    with _serve(env.app, env.client) as (app, cookies), sync_playwright() as pw:
        br = pw.chromium.launch(args=LAUNCH)
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_cookies(cookies)  # type: ignore[arg-type]
        pg = ctx.new_page()
        pg.goto(app + f"/brief/{bid}", wait_until="networkidle")
        pg.evaluate("window.__still = true")
        pg.click("#app-actions .top-more > summary")
        pg.click("#app-actions .top-more a:has-text('Share')")
        pg.wait_for_selector("aside[aria-label='Share']", timeout=5000)
        pg.fill("#f-r_name", "Priya Menon")
        pg.fill("#f-r_email", PRIYA)
        pg.click("aside[aria-label='Share'] button:has-text('Add') >> nth=-1")
        pg.wait_for_selector(".toast-dock .toast:has-text('Added Priya Menon')", timeout=5000)
        assert pg.evaluate("window.__still === true"), "the page reloaded"
        assert "RECIPIENTS · 2" in pg.inner_text("aside[aria-label='Share']").upper()
        ctx.close()
        br.close()


def test_preview_every_state(night) -> None:  # noqa: F811
    OUT.mkdir(parents=True, exist_ok=True)
    env, h, cid, _rid, svc = night
    bid = _bid(svc, cid)
    base = f"/brief/{bid}"
    share = f"{base}?panel=share"
    # the 06:00 email went to the owner
    with svc.sf() as s, tenant_scope(cid):
        c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        delivery.deliver_brief(s, svc.settings, svc.key, svc.relay, c, bid, SIX.date(), SIX)
    with _serve(env.app, env.client) as (app, cookies):
        # the menus
        _shoot(
            app, cookies, [("01-menu-share", base)], open_menu="#app-actions .top-more > summary"
        )
        _shoot(app, cookies, [("02-share-panel", share)])
        # My suggestion's Add for a Business Model owner: the name filled, the cursor in Email
        _shoot(app, cookies, [("03-suggestion-fills-the-name", share + "&fill=Priya+Menon")])
        added = _post(
            env,
            h,
            f"{base}/recipients",
            {"r_name": "Priya Menon", "r_email": PRIYA, "back": share, "via": "share"},
        )
        _shoot(app, cookies, [("04-recipient-added", added)])
        sent = _post(env, h, f"{base}/share/send", {"back": share})
        _shoot(app, cookies, [("05-sending", sent)])
        _jobs(svc)
        _shoot(app, cookies, [("06-sent-toast", sent)])
        rid = added.split("added=")[1].split("&")[0]
        removed = _post(env, h, f"{base}/recipients/{rid}/remove", {"back": share})
        _shoot(app, cookies, [("07-recipient-removed-undo", removed)])
        _post(env, h, f"{base}/recipients", {"r_email": PRIYA, "undo": "1", "back": share})
        changed = _post(
            env,
            h,
            f"{base}/share/delivery",
            {"schedule": "daily", "time": "07:00", "email_format": "simple", "back": share},
        )
        _shoot(app, cookies, [("08-delivery-changed-undo", changed)])
        _post(env, h, f"{base}/share/delivery", {"time": "06:00", "undo": "1", "back": share})
        once = _post(
            env,
            h,
            f"{base}/share/once",
            {"r_name": "Kavya Rao", "r_email": "kavya@partner.example", "back": share},
        )
        _jobs(svc)
        _shoot(app, cookies, [("09-sent-once", once)])
        # Send now off: a Weekly brief between issues; email off in Settings
        with svc.sf() as s, tenant_scope(cid):
            b = s.scalars(sa.select(Brief).where(Brief.id == bid)).one()
            body = {**service.current(s, b).body, "name": "Sales", "schedule": "weekly"}
            body["on"] = "mon"
            weekly = service.create(s, body, actor="preview").id
            s.commit()
        _shoot(app, cookies, [("10-no-issue-today", f"/brief/{weekly}?panel=share")])
        with svc.sf() as s, tenant_scope(cid):
            s.scalars(sa.select(Company).where(Company.id == cid)).one().email_delivery = False
            s.commit()
        _shoot(app, cookies, [("11-email-off", share)])
        with svc.sf() as s, tenant_scope(cid):
            s.scalars(sa.select(Company).where(Company.id == cid)).one().email_delivery = True
            s.commit()
        # the card's ⋯ on the Morning Brief page, and Share over the list
        _shoot(
            app,
            cookies,
            [("12-card-menu", "/brief")],
            open_menu=".card-stack .card-more > summary",
        )
        _shoot(app, cookies, [("13-share-over-the-list", f"/brief?panel=share&b={bid}")])
        # Edit brief › Delivery, on the same partial (unchanged)
        _shoot(app, cookies, [("14-edit-brief-delivery", f"{base}/edit?tab=delivery")])
    print("previews:", OUT)
