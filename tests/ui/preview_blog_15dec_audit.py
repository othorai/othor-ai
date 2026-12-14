# SPDX-License-Identifier: Apache-2.0
"""The app's own Audit log for "The audit log: who changed what, and when" (Inside the product,
15 Dec 2026, 18:00). Dev only, run by hand (needs `make dev`; the sample sources are seeded if
empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_15dec_audit.py -s -p no:cacheprovider \
        -o addopts=""

The sample company's (Indigo Thread Co., invented) night of 1 Nov 2026, no model. After the
night, two real actions through the app's own routes, as the signed-in super admin: the money
floor changed on The business (POST /ontology/floor: a new Business Model version and an
`ontology.floor_changed` event with before and after), and a recipient added to the Leadership
brief (POST /brief/<id>/recipients). Writes tests/ui/blog_15dec_audit.json (the rows as
othor.audit.view reads them: when, who, kind, what, details) and screenshots of /audit (every
kind, any time) with the floor change's Details open, at 1440 and 390, to
~/Desktop/othor-preview/blog-2026-12-15/raw/, which make_blog_15dec_audit_figures.py cuts."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

import sqlalchemy as sa

from tests.ui.preview_blog_11dec import _port
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "Desktop" / "othor-preview" / "blog-2026-12-15" / "raw"
OUT = ROOT / "tests" / "ui" / "blog_15dec_audit.json"


def test_blog_15dec_audit(night) -> None:  # noqa: F811
    from othor.audit import view, words
    from othor.briefs.models import Brief
    from othor.core.models import Event
    from othor.core.tenancy import tenant_scope

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, h, cid, _rid, svc = night

    with svc.sf() as s, tenant_scope(cid):
        briefs = s.scalars(sa.select(Brief).order_by(Brief.created_at)).all()
        lead = next((b for b in briefs if "leader" in b.name.lower()), briefs[0])
        bid = str(lead.id)

    # two real actions, through the app's routes
    tok = env.csrf(h + "/ontology")
    r = env.client.post(h + "/ontology/floor", data={"csrf": tok, "value": "₹3 L"})
    assert r.status_code == 200, r.status_code
    tok = env.csrf(h + f"/brief/{bid}")
    r = env.client.post(
        h + f"/brief/{bid}/recipients",
        data={
            "csrf": tok,
            "r_email": "head.finance@indigothread.example",
            "r_name": "Head of Finance",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303, r.status_code

    with svc.sf() as s, tenant_scope(cid):
        actions = Counter(s.scalars(sa.select(Event.action)).all())
        f = view.Filters.of("", "", "all")
        rows = view.every_row(s, f, svc.clock())
        kinds = Counter(r.kind for r in rows)
        out: dict[str, Any] = {
            "night": "2026-11-01",
            "source": "tests/ui/preview_blog_15dec_audit.py: the sample night of 1 Nov 2026, "
            "no model, then a floor change and a recipient added through the app's routes",
            "events": sum(actions.values()),
            "rows": len(rows),
            "by_kind": dict(kinds.most_common()),
            "kinds": [label for _k, label in words.KINDS],
            "sentences": len(words.WORDS),
            "actions": dict(actions.most_common()),
            "top": [
                {
                    "when": r.when,
                    "who": r.who,
                    "kind": r.kind,
                    "what": r.text,
                    "details": r.details,
                    "note": r.note,
                }
                for r in rows[:40]
            ],
        }
    csv_r = env.client.get(h + "/audit.csv?who=&kind=&days=all")
    assert csv_r.status_code == 200, csv_r.status_code
    out["csv_head"] = csv_r.text.splitlines()[:6]
    out["csv_rows"] = len(csv_r.text.splitlines()) - 1
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str)[:6000])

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
    from playwright.sync_api import sync_playwright

    RAW.mkdir(parents=True, exist_ok=True)
    cookies = [
        {
            "name": c.name,
            "value": c.value,
            "domain": c.domain or f"indigothread.{BASE}",
            "path": c.path or "/",
        }
        for c in env.client.cookies.jar
    ]
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
                ctx = b.new_context(
                    viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2
                )
                ctx.add_cookies(cookies)  # type: ignore[arg-type]
                pg = ctx.new_page()
                pg.goto(app + "/audit?who=&kind=&days=all", wait_until="networkidle")
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(RAW / f"audit-{tag}.png"), full_page=True)
                # the floor change's Details, opened in place
                row = pg.locator("details.audit-row").first
                if row.count():
                    row.locator("summary").click()
                    pg.wait_for_timeout(400)
                    pg.screenshot(path=str(RAW / f"audit-open-{tag}.png"), full_page=True)
                    row.screenshot(path=str(RAW / f"audit-row-{tag}.png"))
                pg.locator("#audit-body").screenshot(path=str(RAW / f"audit-body-{tag}.png"))
                # Business Model only
                pg.goto(app + "/audit?who=&kind=model&days=all", wait_until="networkidle")
                pg.wait_for_timeout(400)
                pg.screenshot(path=str(RAW / f"audit-model-{tag}.png"), full_page=True)
                pg.goto(app + "/ontology?panel=history", wait_until="networkidle")
                pg.wait_for_timeout(600)
                pg.screenshot(path=str(RAW / f"history-{tag}.png"), full_page=False)
                ctx.close()
            b.close()
    finally:
        server.should_exit = True
        th.join(5)
