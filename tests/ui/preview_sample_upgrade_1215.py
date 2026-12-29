# SPDX-License-Identifier: Apache-2.0
"""Previews of the sample companies upgrade (owner OK 14 Dec 2026), on the real app shell. Dev
only (needs `make dev`'s sample databases):

    uv run pytest tests/ui/preview_sample_upgrade_1215.py -s -p no:cacheprovider -o addopts=""

- Indigo Thread's 1 Nov night: the "one part hid another" finding's chart (figure style 19,
  option B) on its panel; the Business Model's level card (3 of 3, its watches).
- Sunny Oak's 1 Dec night: the brief (seven headline numbers, six tiles), What's ahead (five
  goals), the goals on the Business Model page, the level card, and its "one part hid another"
  findings' charts (order value and net revenue, both by channel).

Into ~/Desktop/othor-preview/sample-upgrade-1215/."""

from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

import sqlalchemy as sa

from othor.core.tenancy import system_scope, tenant_scope
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE, make_env, signup
from tests.web.test_brief_pdf import _brief_id
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "sample-upgrade-1215"
GOLDEN_US = dt.date(2026, 12, 1)


def _nhg(svc, cid, rid) -> list[str]:
    from othor.engine.models import Finding

    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).all()
        return [r.fingerprint for r in rows if r.detector == "net_hiding_gross"]


def _shoot(pg, base: str, bid: str, fps: list[str], tag: str) -> None:
    for i, fp in enumerate(fps, 1):
        pg.goto(f"{base}/sweep", wait_until="networkidle")
        pg.locator(f'a[href^="/sweep/finding/{fp}"]').first.click()
        pg.wait_for_load_state("networkidle")
        pg.wait_for_timeout(700)
        pg.screenshot(path=str(OUT / f"{tag}-1{i}-finding-one-part-hid-another-chart-B.png"))
    pg.goto(f"{base}/ontology", wait_until="networkidle")
    pg.wait_for_timeout(400)
    pg.screenshot(path=str(OUT / f"{tag}-20-business-model-level-3-of-3.png"))
    lv = pg.get_by_text("Full potential").first  # the level checklist
    if lv.count() and lv.is_visible():
        lv.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / f"{tag}-21-business-model-levels.png"))
    pg.goto(f"{base}/brief/{bid}", wait_until="networkidle")
    pg.wait_for_timeout(500)
    pg.screenshot(path=str(OUT / f"{tag}-30-brief-top.png"))
    sec = pg.locator('section[aria-label="What\'s ahead"]').first
    if sec.count() and sec.is_visible():
        sec.scroll_into_view_if_needed()
        pg.wait_for_timeout(300)
        sec.screenshot(path=str(OUT / f"{tag}-31-brief-whats-ahead-goals.png"))


def _browser(p, cookie: str, host: str):
    name, val = cookie.split("=", 1)
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
    ctx.add_cookies([{"name": name, "value": val, "domain": host, "path": "/"}])
    return b, ctx.new_page()


def test_preview_indigo(night) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    from othor.engine.models import Watch
    from tests.fixtures.sample_company.ontology import watches

    env, h, cid, rid, svc = night
    OUT.mkdir(parents=True, exist_ok=True)
    with svc.sf() as s, tenant_scope(cid):  # the board 5e watches already run in this world
        have = {w.label for w in s.scalars(sa.select(Watch))}
    assert have == {w["label"] for w in watches()}
    bid = _brief_id(env, h)
    fps = _nhg(svc, cid, rid)
    with serve(env.app) as port, sync_playwright() as p:
        b, pg = _browser(p, session_cookie(env), f"indigothread.{BASE}")
        _shoot(pg, f"http://indigothread.{BASE}:{port}", bid, fps, "indigo")
        b.close()


def _us_world(env, tmp: Path):
    """Sunny Oak in a web app: signed up, set up as `install_us` leaves it (sources on the e2e
    databases loaded as of 1 Dec, the Business Model confirmed, its watches), then 1 Dec run."""
    from othor.connectors import credentials
    from othor.connectors.models import Source
    from othor.core.models import Company, SetupState
    from othor.engine import orchestrator
    from othor.engine.context import EngineContext
    from othor.ontology import service
    from tests.fixtures.sample_company.app_demo import start_watches
    from tests.fixtures.sample_us import company as co
    from tests.fixtures.sample_us import e2e
    from tests.fixtures.sample_us.catalog import catalog_from_generator
    from tests.fixtures.sample_us.generate import generate
    from tests.fixtures.sample_us.ontology import sample_ontology, watches
    from tests.integration.run_world import _confirm_tabs
    from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN

    env.clock.t = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)  # 6 AM in Chicago
    signup(env, name="Marisol Keane", email="marisol@sunnyoak.example",
           company=co.NAME, slug="sunnyoak")  # fmt: skip
    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, system_scope("preview"):
        c = s.scalars(sa.select(Company).where(Company.slug == "sunnyoak")).one()
        c.currency, c.timezone, c.fiscal_year_start_month = "USD", co.TIMEZONE, 1
        cid = c.id
        s.commit()
    ctx = EngineContext(svc.settings, svc.sf, svc.key, clock=lambda: env.clock.t)
    erp_url, dw_url = e2e.ensure_databases(ERP_ADMIN, DW_ADMIN)
    smp = generate(as_of=GOLDEN_US)
    e2e.load_night(smp, erp_url, dw_url, ctx.settings.sample_dir / "sheets")
    with svc.sf() as s, tenant_scope(cid):
        ids = catalog_from_generator(s, smp, erp_schema=e2e.ERP_DB)
        for name, sid in ids.items():
            src = s.scalars(sa.select(Source).where(Source.id == sid)).one()
            if src.kind == "gsheets":
                _confirm_tabs(s, src, smp)
                continue
            src.config = e2e.config(name)
            credentials.store(s, ctx.key, cid, sid, {"password": "othor_ro_dev"})
        service.apply(s, e2e.retarget(sample_ontology()), actor="preview", reason="Sample")
        service.confirm(s, actor="preview")
        start_watches(s, watches(), since=GOLDEN_US, actor="preview")
        st = s.scalars(sa.select(SetupState)).first()
        if st is None:
            s.add(SetupState(company_id=cid, current_step="done", step_data={}))
        else:
            st.current_step = "done"
        c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        r = orchestrator.start(
            s, c, kind="nightly", run_date=GOLDEN_US, now=ctx.clock(), image_version="0.1.0"
        )
        s.commit()
        rid = r.id
    with tenant_scope(cid):
        assert orchestrator.execute(ctx, rid) == "done"
    return cid, rid, svc


def test_preview_sunny_oak(need_sources, tmp_path) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    with make_env(tmp_path) as env:
        cid, rid, svc = _us_world(env, tmp_path)
        h = env.host("sunnyoak")
        bid = _brief_id(env, h)
        fps = _nhg(svc, cid, rid)
        assert fps, "Sunny Oak's 1 Dec night has its 'one part hid another' findings"
        cookies = [copy.copy(c) for c in env.client.cookies.jar]
        assert cookies
        with serve(env.app) as port, sync_playwright() as p:
            b, pg = _browser(p, session_cookie(env), f"sunnyoak.{BASE}")
            _shoot(pg, f"http://sunnyoak.{BASE}:{port}", bid, fps, "sunnyoak")
            b.close()
