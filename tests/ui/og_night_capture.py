# SPDX-License-Identifier: Apache-2.0
"""The share image's night (owner, 27 Nov 2026): the sample company run night by night, as the
100-night check runs it (tests/e2e/test_nights.py), up to the night the share image shows, on a
fresh test app; then that night's Leadership brief, its first item's "How it's calculated" and the
brief on a phone are saved at 2x for othor_site/scripts/make_og_image.py. The 1 Nov brief (South
fell while West hid it) is on every other page, so the share image tells another night's story.

    OTHOR_OG_NIGHT=<folder> PYTEST_XDIST_WORKER=og .venv/bin/python -m pytest \\
        tests/ui/og_night_capture.py -s -p no:cacheprovider -p no:xdist -o addopts=""

Writes <folder>/brief.png (1440 wide), finding.png (1440, item 01's drawer, "How it's
calculated") and phone.png (390 wide). OTHOR_OG_DATE picks the night (default 2026-10-24:
"Ravira Exports stopped invoicing on 9 Oct.", item 01 the Coimbatore dispatch-time spread);
OTHOR_OG_FROM the first night (default 25 Jul, as the 100-night check: about 18 minutes);
OTHOR_OG_REUSE=<a finished run's tmp folder> only takes the screenshots again. Needs `make dev`
(the sample MySQL and Postgres) and the built CSS. Dev only.
"""

from __future__ import annotations

import datetime as dt
import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import system_scope, tenant_scope
from othor.engine import orchestrator
from othor.engine.context import EngineContext
from tests.fixtures.sample_company import e2e
from tests.fixtures.sample_company.history import prior_snapshots
from tests.integration.run_world import add_watches, confirm_sample, require_sources
from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE, Env, make_env, signup, snapshot

OUT = os.environ.get("OTHOR_OG_NIGHT", "")
NIGHT = dt.date.fromisoformat(os.environ.get("OTHOR_OG_DATE", "2026-10-24"))
FROM = dt.date.fromisoformat(os.environ.get("OTHOR_OG_FROM", "2026-07-25"))
REUSE = os.environ.get("OTHOR_OG_REUSE", "")
pytestmark = pytest.mark.skipif(not OUT, reason="set OTHOR_OG_NIGHT=<folder>")


def _at(night: dt.date) -> dt.datetime:
    # 2:05 AM IST on the night's date, as the e2e nights
    return dt.datetime.combine(night - dt.timedelta(days=1), dt.time(20, 35), tzinfo=dt.UTC)


def test_capture(tmp_path: Path) -> None:
    out = Path(OUT)
    out.mkdir(parents=True, exist_ok=True)
    if REUSE:  # a finished run's folder: only the screenshots again
        snapshot(Path(REUSE), tmp_path)
    with make_env(tmp_path) as env:
        if REUSE:
            svc = env.app.state.services  # type: ignore[attr-defined]
            with svc.sf() as s, system_scope("og"):
                cid = s.scalars(sa.select(Company.id).where(Company.slug == "indigothread")).one()
        else:
            cid = _run_nights(env)
        print("folder:", tmp_path)
        env.clock.t = dt.datetime.combine(NIGHT, dt.time(3, 0), tzinfo=dt.UTC)  # 8:30 AM IST
        _login(env)
        _shoot(env, cid, out)


def _run_nights(env: Env) -> uuid.UUID:
    require_sources()
    nights = [FROM + dt.timedelta(days=i) for i in range((NIGHT - FROM).days + 1)]
    env.clock.t = _at(nights[0])
    signup(env)
    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, system_scope("og"):
        cid: uuid.UUID = s.scalars(
            sa.select(Company.id).where(Company.slug == "indigothread")
        ).one()
    first = nights[0] - dt.timedelta(days=1)
    clock = {"t": _at(first)}
    ctx = EngineContext(svc.settings, svc.sf, svc.key, clock=lambda: clock["t"])
    erp_url, dw_url = e2e.ensure_databases(ERP_ADMIN, DW_ADMIN)
    c = e2e.as_of(first)
    e2e.load_night(c, erp_url, dw_url, ctx.settings.sample_dir / "sheets")
    confirm_sample(ctx, cid, c, with_mis=True, e2e=True, without=("skarfab_pause",))
    with svc.sf() as s, tenant_scope(cid):
        add_watches(s, before=nights[0])
        company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        f = orchestrator.start_fixture(
            ctx,
            s,
            company,
            run_date=first,
            points={"erp_db": prior_snapshots(c, nights[0])},
            image_version="0.1.0",
        )
        s.commit()
        fid = f.id
    with tenant_scope(cid):
        assert orchestrator.execute(ctx, fid) == "done"
    for night in nights:  # the Surat (28 Oct) and Skarfab (30 Oct) answers come later
        clock["t"] = _at(night)
        e2e.load_night(e2e.as_of(night), erp_url, dw_url, ctx.settings.sample_dir / "sheets")
        with svc.sf() as s, tenant_scope(cid):
            add_watches(s, on=night)
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            r = orchestrator.start(
                s, company, kind="nightly", run_date=night, now=ctx.clock(), image_version="0.1.0"
            )
            s.commit()
            rid = r.id
        with tenant_scope(cid):
            assert orchestrator.execute(ctx, rid) == "done", night
    return cid


def _login(env: Env) -> None:
    """A fresh session at the night's clock: the sign-up's is months old by then."""
    host = env.host("indigothread")
    env.client.cookies.clear()
    tok = env.csrf(f"{host}/login")
    env.client.post(f"{host}/login", data={"csrf": tok, "email": "uk@indigothread.example"})
    env.client.post(f"{host}/login/code", data={"csrf": tok, "code": env.last_code()})
    assert session_cookie(env), "no session"


def _shoot(env: Env, cid: uuid.UUID, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    from othor.briefs import service as briefs
    from othor.briefs.models import BriefIssue

    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, tenant_scope(cid):
        bid = next(b for b in briefs.active(s) if b.is_default).id
        issue = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == bid, BriefIssue.date == NIGHT)
        ).one()
        print("headline:", issue.title)
        items = (issue.body or {}).get("items") or []
        for i in items:
            print("item:", i.get("title"))
        fp = items[0]["fingerprint"]
    cookie = session_cookie(env).split("=", 1)[1]
    with serve(env.app) as port, sync_playwright() as p:
        host = f"http://indigothread.{BASE}:{port}"
        b = p.chromium.launch()
        shots = {
            "brief": (f"/brief/{bid}?date={NIGHT}", 1440, 900, True),
            "finding": (f"/brief/{bid}/finding/{fp}?tab=test&date={NIGHT}", 1440, 1100, False),
            "phone": (f"/brief/{bid}?date={NIGHT}", 390, 844, True),
        }
        for name, (path, w, h, full) in shots.items():
            cx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            cx.add_cookies([{"name": "othor_session", "value": cookie, "url": host}])
            pg = cx.new_page()
            pg.goto(host + path, wait_until="networkidle")
            pg.wait_for_timeout(800)
            assert "/login" not in pg.url, pg.url
            pg.screenshot(path=str(out / f"{name}.png"), full_page=full)
            if name == "brief":
                # the app as it looks scrolled to the headline numbers: the side menu stays,
                # the numbers' tiles at the top of the panel (share image D, owner 27 Nov 2026);
                # 1280 wide, so the side menu and the tiles fit the share image's frame
                pg.set_viewport_size({"width": 1280, "height": 900})
                pg.wait_for_timeout(300)
                pg.evaluate(
                    "() => { const h = [...document.querySelectorAll('h2,h3,p,div')]"
                    ".find(e => e.textContent.trim().toLowerCase() === 'headline numbers');"
                    "const y = h.getBoundingClientRect().top + window.scrollY - 36;"
                    "window.scrollTo(0, y); }"
                )
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(out / "tiles.png"))
            cx.close()
        # every chart the night's pages draw (render_svg), as it is on the page, for the
        # chart-only LinkedIn covers: <folder>/charts/<page>-<n>-<chart id>.svg
        pages = {
            "brief": f"/brief/{bid}?date={NIGHT}&view=full",
            **{
                f"item{n}": f"/brief/{bid}/finding/{i['fingerprint']}?tab=test&date={NIGHT}"
                for n, i in enumerate(items, start=1)
            },
            "forecasts": "/forecasts",
            "sweep": "/sweep",
        }
        (out / "charts").mkdir(exist_ok=True)
        cx = b.new_context(viewport={"width": 1440, "height": 900})
        cx.add_cookies([{"name": "othor_session", "value": cookie, "url": host}])
        pg = cx.new_page()
        for name, path in pages.items():
            pg.goto(host + path, wait_until="networkidle")
            svgs = pg.eval_on_selector_all(
                "svg[data-chart]",
                "els => els.map(e => [e.getAttribute('data-chart'), e.outerHTML])",
            )
            for n, (cid_, svg) in enumerate(svgs):
                safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in cid_)[:60]
                (out / "charts" / f"{name}-{n:02d}-{safe}.svg").write_text(svg)
            print(name, len(svgs), "charts")
        cx.close()
        b.close()
