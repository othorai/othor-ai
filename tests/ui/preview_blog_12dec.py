# SPDX-License-Identifier: Apache-2.0
"""The app's own screens and the night's own figures for the two short posts of 12 Dec 2026:
"Read-only, in place" (Built in the open, 09:00) and "Snooze, mute or watch" (Inside the product,
18:00). Dev only, run by hand (needs `make dev`; the sample sources are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_12dec.py -s -p no:cacheprovider -o addopts=""

The sample company's night of 1 Nov 2026, no model. Writes tests/ui/blog_12dec_night.json: every
statement the night sent to the sample sources (`run_query`: how many, how many rows came back,
how many name a personal column), the night's open findings in Sweep's order, and what Sweep
says after one is snoozed and one muted through the app's own routes; and full-page screenshots
to ~/Desktop/othor-preview/blog-2026-12-12/raw/, which make_blog_12dec_figures.py cuts. The scan
figures (tables, statistics queries, personal columns, the writer refused) are
othor_site/scripts/blog_12dec_numbers.py's, read from the sample sources directly."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from tests.ui.preview_blog_11dec import _port
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import _post, night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "Desktop" / "othor-preview" / "blog-2026-12-12" / "raw"


def _night_queries(svc: Any, cid: Any, rid: Any) -> dict[str, Any]:
    import datetime as dt

    from othor.connectors.models import RunQuery, Source
    from othor.connectors.sql.engine import SqlCreds
    from othor.connectors.sql.query_log import PersonalColumnInQuery, QueryLog, guard_sql
    from othor.connectors.sql.scan import scan
    from othor.core.tenancy import tenant_scope

    # the personal columns as the scan finds them (by name, never by value), per table
    personal: dict[str, set[str]] = {}
    for c in (
        SqlCreds(
            "postgresql", "localhost", 5443, "sales_dw", "othor_ro", "othor_ro_dev", "disable", ()
        ),
        SqlCreds("mysql", "localhost", 3307, "erp_db", "othor_ro", "othor_ro_dev", "disable"),
    ):
        for t in scan(c, log=QueryLog(), today=dt.date(2026, 11, 4)):
            cols = {x.name.lower() for x in t.columns if x.personal_kind}
            if cols:
                personal[t.name.lower()] = cols
    with svc.sf() as s, tenant_scope(cid):
        names = {x.id: (x.kind, x.name) for x in s.scalars(sa.select(Source)).all()}
        qs = s.scalars(sa.select(RunQuery).where(RunQuery.run_id == rid)).all()
        by: dict[str, dict[str, int]] = {}
        for q in qs:
            kind, name = names.get(q.source_id, ("?", "?"))
            b = by.setdefault(name, {"kind": kind, "queries": 0, "rows": 0, "grouped": 0})  # type: ignore[dict-item]
            b["queries"] += 1
            b["rows"] += q.rows
            b["grouped"] += int("group by" in q.sql.lower())
        named = 0
        for q in qs:
            try:
                guard_sql(q.sql, personal)
            except PersonalColumnInQuery:
                named += 1
        agg = ("count(", "sum(", "max(", "min(", "avg(")
        summed = sum(
            1 for q in qs if "group by" in q.sql.lower() or any(a in q.sql.lower() for a in agg)
        )
        writes = sum(
            1 for q in qs if q.sql.lstrip().split(None, 1)[0].lower() not in ("select", "with")
        )
        return {
            "queries": len(qs),
            "rows": sum(q.rows for q in qs),
            "by_source": by,
            "naming_personal": named,
            "aggregate": summed,
            "personal_map": {k: sorted(v) for k, v in personal.items()},
            "not_select": writes,
            "sources": sorted({f"{k}:{n}" for k, n in names.values()}),
        }


def _findings(svc: Any, cid: Any, rid: Any) -> list[dict[str, Any]]:
    from othor.core.tenancy import tenant_scope
    from othor.engine.models import Finding

    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(
            sa.select(Finding).where(Finding.run_id == rid, Finding.status == "open")
        ).all()
        return [
            {
                "fp": r.fingerprint,
                "detector": r.detector,
                "metric": r.metric,
                "value": r.breakdown_value,
                "money": r.money,
                "change": r.change,
                "days_open": r.days_open,
                "title": (r.body.get("text") or {}).get("title"),
            }
            for r in rows
        ]


def _tabs(page: str) -> dict[str, int]:
    import re

    out = {}
    for k in ("Findings", "Watching", "Suppressed", "Resolved"):
        m = re.search(rf"{k} · (\d+)", page)
        out[k] = int(m.group(1)) if m else -1
    return out


def test_blog_12dec(night) -> None:  # noqa: F811
    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, h, cid, rid, svc = night
    out: dict[str, Any] = {"night": "2026-11-01"}
    out["reads"] = _night_queries(svc, cid, rid)
    out["findings"] = _findings(svc, cid, rid)
    out["tabs_before"] = _tabs(env.client.get(h + "/sweep").text)
    # one snoozed, one muted, through the app's own routes (as the owner would press them)
    snooze = next(f for f in out["findings"] if f["detector"] == "missing_records")
    mute = next(
        (f for f in out["findings"] if f["detector"] == "rising_variance"),
        None,
    )
    out["snoozed"] = snooze
    out["muted"] = mute
    import uvicorn

    port = _port()
    server = uvicorn.Server(
        uvicorn.Config(cast(Any, env.app), host="127.0.0.1", port=port, log_level="warning")
    )
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    app = f"http://indigothread.{BASE}:{port}"
    from othor.connectors.models import Source
    from othor.core.tenancy import tenant_scope

    with svc.sf() as s, tenant_scope(cid):
        srcs = {x.name: str(x.id) for x in s.scalars(sa.select(Source)).all()}
    out["source_ids"] = srcs
    from playwright.sync_api import sync_playwright

    RAW.mkdir(parents=True, exist_ok=True)

    def cookies() -> list[dict[str, Any]]:
        return [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain or f"indigothread.{BASE}",
                "path": c.path or "/",
            }
            for c in env.client.cookies.jar
        ]

    def shoot(pg: Any, path: str, name: str, tag: str, js: str | None = None) -> None:
        pg.goto(app + path, wait_until="networkidle")
        if js:
            pg.evaluate(js)
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(RAW / f"{name}-{tag}.png"), full_page=True)

    pg_id = srcs.get("sales_dw") or next(iter(srcs.values()))
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
            ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2)
            ctx.add_cookies(cookies())  # type: ignore[arg-type]
            pg = ctx.new_page()
            shoot(
                pg,
                "/sources?panel=connect&kind=postgres",
                "connect-pg",
                tag,
                "document.querySelectorAll('details.conn-step').forEach(d => d.open = true)",
            )
            shoot(pg, f"/sources?panel=manage&s={pg_id}", "manage-pg", tag)
            shoot(pg, f"/sources?panel=tables&s={pg_id}&tab=excluded", "excluded-pg", tag)
            if mute:
                shoot(pg, f"/sweep/watch/{mute['fp']}", "watch-draft", tag)
            ctx.close()
        r = _post(env, h, f"/sweep/finding/{snooze['fp']}/snooze")
        assert r.status_code == 303
        if mute:
            r = _post(env, h, f"/sweep/finding/{mute['fp']}/mute")
            assert r.status_code == 303
        # the mute's own date as the night's clock has it (the row takes the wall clock)
        from othor.engine.models import Mute

        with svc.sf() as s, tenant_scope(cid):
            for m in s.scalars(sa.select(Mute)).all():
                m.created_at = env.clock.t
            s.commit()
        page = env.client.get(h + "/sweep?tab=suppressed").text
        out["tabs_after"] = _tabs(page)
        out["snoozed_line"] = "Snoozed until" in page
        for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
            ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2)
            ctx.add_cookies(cookies())  # type: ignore[arg-type]
            pg = ctx.new_page()
            shoot(pg, "/sweep?tab=suppressed", "suppressed", tag)
            ctx.close()
        b.close()
    server.should_exit = True
    th.join(5)
    # only what the posts use: the count of open findings, and the two held (the others' titles
    # stay out of the file)
    out["findings"] = len(out["findings"])
    text = json.dumps(out, indent=1, default=str)
    (ROOT / "tests" / "ui" / "blog_12dec_night.json").write_text(text + "\n")
    print(text[:6000])
    print("screens in", RAW)
