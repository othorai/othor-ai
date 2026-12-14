# SPDX-License-Identifier: Apache-2.0
"""The app screenshots and computed figures inside the two posts of 30 Nov 2026, "The Action
plan" (Inside the product, 09:00) and "The Business Model" (Inside the product, 18:00). The
sample company (Indigo Thread Co., invented) run night by night as the 100-night check runs it
(tests/ui/og_night_capture.py), up to the morning of 16 Sep 2026: its Leadership brief's Action
plan holds one action of each kind (a goal off track, a finding, a watch past its limit), and no
South / Ravira Exports story (owner, 27 Nov 2026: that brief is overused). Dev only, run by hand
(needs `make dev`, about 10 minutes):

    OTHOR_OG_NIGHT=unused OTHOR_OG_FROM=2026-07-25 OTHOR_OG_DATE=2026-09-16 \\
        PYTEST_XDIST_WORKER=blog .venv/bin/python -m pytest \\
        tests/ui/preview_blog_30nov.py -s -p no:cacheprovider -p no:xdist -o addopts=""

OTHOR_OG_REUSE=<a finished run's tmp folder> only takes the screenshots again. Writes the night's
actions and the Business Model's counts to tests/ui/blog_30nov.json (read by
othor_site/scripts/make_blog_30nov_figures.py) and the raw screenshots (png, 2x) to
OTHOR_BLOG_SHOTS (default blog-30nov in the system temp folder)."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import system_scope, tenant_scope
from tests.ui import og_night_capture as og
from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE, make_env, snapshot

ROOT = Path(__file__).resolve().parents[2]
SHOTS = Path(os.environ.get("OTHOR_BLOG_SHOTS") or Path(tempfile.gettempdir()) / "blog-30nov")


def test_blog_30nov(tmp_path: Path) -> None:
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    night = og.NIGHT
    if og.REUSE:
        snapshot(Path(og.REUSE), tmp_path)
    with make_env(tmp_path) as env:
        svc = env.app.state.services  # type: ignore[attr-defined]
        if og.REUSE:
            with svc.sf() as s, system_scope("blog"):
                cid = s.scalars(sa.select(Company.id).where(Company.slug == "indigothread")).one()
        else:
            cid = og._run_nights(env)
        print("folder:", tmp_path)
        env.clock.t = dt.datetime.combine(night, dt.time(3, 0), tzinfo=dt.UTC)  # 8:30 AM IST
        og._login(env)
        data = _figures(svc, cid, night)
        path = ROOT / "tests" / "ui" / "blog_30nov.json"
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        _shoot(env, cid, night)


def _figures(svc, cid: uuid.UUID, night: dt.date) -> dict:  # type: ignore[no-untyped-def]
    from othor.briefs import service as briefs
    from othor.briefs.models import BriefIssue
    from othor.ontology import service as onto
    from othor.ontology.models import OntologyVersion, Question

    with svc.sf() as s, tenant_scope(cid):
        out: dict = {"night": night.isoformat(), "briefs": []}
        for b in briefs.active(s):
            issue = s.scalars(
                sa.select(BriefIssue).where(BriefIssue.brief_id == b.id, BriefIssue.date == night)
            ).first()
            if issue is None:
                continue
            body = issue.body or {}
            out["briefs"].append(
                {
                    "name": b.name,
                    "default": b.is_default,
                    "title": issue.title,
                    "items": [i.get("title") for i in body.get("items") or []],
                    "actions": [
                        {
                            k: a.get(k)
                            for k in ("kind", "text", "template", "who", "by", "status", "figures")
                        }
                        for a in body.get("actions") or []
                    ],
                }
            )
        # the week before: the default brief's actions night by night (the post's week figure)
        bid = next(b for b in briefs.active(s) if b.is_default).id
        out["week"] = [
            {
                "date": i.date.isoformat(),
                "actions": [
                    {k: a.get(k) for k in ("kind", "text", "status")}
                    for a in (i.body or {}).get("actions") or []
                ],
            }
            for i in s.scalars(
                sa.select(BriefIssue)
                .where(
                    BriefIssue.brief_id == bid,
                    BriefIssue.date >= night - dt.timedelta(days=6),
                    BriefIssue.date <= night,
                )
                .order_by(BriefIssue.date)
            )
        ]
        recs = onto.active(s)
        out["records"] = dict(Counter(r.type for r in recs))
        out["records_by_creator"] = dict(Counter(r.created_by for r in recs))
        out["versions"] = [
            {"number": v.number, "reason": v.reason, "by": v.created_by, "at": v.created_at}
            for v in s.scalars(sa.select(OntologyVersion).order_by(OntologyVersion.number))
        ]
        out["questions"] = [
            {"kind": q.kind, "status": q.status, "text": q.text}
            for q in s.scalars(sa.select(Question).order_by(Question.rank_key))
        ]
    return out


def _shoot(env, cid: uuid.UUID, night: dt.date) -> None:  # type: ignore[no-untyped-def]
    from playwright.sync_api import sync_playwright

    from othor.briefs import service as briefs

    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, tenant_scope(cid):
        bid = next(b for b in briefs.active(s) if b.is_default).id
    SHOTS.mkdir(parents=True, exist_ok=True)
    cookie = session_cookie(env).split("=", 1)[1]
    with serve(env.app) as port, sync_playwright() as p:
        host = f"http://indigothread.{BASE}:{port}"
        b = p.chromium.launch()

        def page(w: int, h: int):  # type: ignore[no-untyped-def]
            cx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
            cx.add_cookies([{"name": "othor_session", "value": cookie, "url": host}])
            return cx, cx.new_page()

        def go(pg, path: str) -> None:  # type: ignore[no-untyped-def]
            pg.goto(host + path, wait_until="networkidle")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(600)
            assert "/login" not in pg.url, pg.url

        # whole pages, desktop and phone
        full = {
            "action-plan": "/action-plan",
            "home": "/home",
            "brief": f"/brief/{bid}?date={night}",
            "bm": "/ontology?tab=business",
            "bm-review": "/ontology?tab=review",
            "bm-level": "/ontology?tab=level",
            "bm-numbers": "/ontology?tab=numbers",
            "bm-history": "/ontology?panel=history",
        }
        for w, h, tag in ((1440, 900, ""), (390, 844, "-phone")):
            cx, pg = page(w, h)
            for name, path in full.items():
                go(pg, path)
                pg.screenshot(path=str(SHOTS / f"{name}{tag}.png"), full_page=True)
            cx.close()
        # parts of pages, desktop
        cx, pg = page(1440, 1400)
        parts = [
            ("/home", ".wtd-home", "home-card"),
            (f"/brief/{bid}?date={night}", "#action-plan", "brief-section"),
            ("/action-plan", "main", "action-plan-main"),
            ("/ontology?panel=history", "[role=dialog], .panel, aside", "bm-history-panel"),
        ]
        for path, sel, name in parts:
            go(pg, path)
            loc = pg.locator(sel).first
            if loc.count():
                loc.screenshot(path=str(SHOTS / f"{name}.png"))
        cx.close()
        b.close()
