# SPDX-License-Identifier: Apache-2.0
"""The app's own Share panel and read-only link for "Sharing a brief" (Inside the product, 18 Dec
2026, 18:00). Dev only, run by hand (needs `make dev`; the sample sources are seeded if empty):

    .venv/bin/python -m pytest tests/ui/preview_blog_18dec_share.py -s -p no:cacheprovider \
        -o addopts=""

The sample company's (Indigo Thread Co., invented) night of 1 Nov 2026, no model. Then, as the
signed-in super admin: the Leadership brief's Share panel with Othor AI's suggestion; the
suggested person added through the app's own route (POST /brief/<id>/recipients, via share,
suggested); the panel again; the 06:00 email sent by the app's own delivery; the new recipient's
read-only link opened with no session. Writes tests/ui/blog_18dec_share.json (the panel's words as
othor.web.brief_view.share_view makes them, the links' lifetimes from othor.mail.links) and
screenshots at 1440 and 390 to ~/Desktop/othor-preview/blog-2026-12-18/raw/, which
make_blog_18dec_figures.py cuts."""

from __future__ import annotations

import datetime as dt
import json
import re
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
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "Desktop" / "othor-preview" / "blog-2026-12-18" / "raw"
OUT = ROOT / "tests" / "ui" / "blog_18dec_share.json"
DAY = dt.date(2026, 11, 1)
CLICK = "14 customers"  # the finding panel, cut above its question line (it names a person)
SIX = dt.datetime(2026, 11, 1, 0, 30, tzinfo=dt.UTC)


def _view(svc: Any, cid: Any, bid: Any) -> dict[str, Any]:
    from othor.core.models import Company
    from othor.core.tenancy import tenant_scope
    from othor.web import brief_view

    with svc.sf() as s, tenant_scope(cid):
        from othor.briefs.models import Brief

        b = s.get(Brief, bid)
        v = brief_view.share_view(s, svc.settings, s.get(Company, cid), b, DAY)
        assert v is not None
        sg = v.suggestion
        return {
            "brief": b.name,
            "subtitle": v.subtitle,
            "rows": [{"name": r.name, "how": r.how} for r in v.rows],
            "count": v.count,
            "suggestion": (
                {
                    "name": sg.name,
                    "email": sg.email,
                    "role": sg.role,
                    "reason": sg.reason,
                    "kind": sg.kind,
                }
                if sg
                else None
            ),
            "foot": v.foot,
            "can_send": v.can_send,
        }


def test_blog_18dec_share(night) -> None:  # noqa: F811
    from othor.briefs import share
    from othor.briefs.models import Brief
    from othor.core.models import Company
    from othor.core.tenancy import tenant_scope
    from othor.mail import delivery, links
    from othor.mail.models import OPEN, UNSUBSCRIBE

    subprocess.run([sys.executable, "scripts/build_css.py"], cwd=ROOT, check=True)
    env, h, cid, _rid, svc = night
    env.clock.t = SIX

    with svc.sf() as s, tenant_scope(cid):
        briefs = s.scalars(sa.select(Brief).order_by(Brief.created_at)).all()
        ids = [b.id for b in briefs]

    # The night's question is for the Head of Sales, a name the research notes keep out of
    # posts. She is added and taken off again through the app's own routes, as an admin would;
    # a person taken off is never suggested again, so the panel shows the next suggestion.
    for bid0 in ids:
        v0 = _view(svc, cid, bid0)
        sg0 = v0["suggestion"]
        if not sg0 or "Priya" not in sg0["name"]:
            continue
        mail0 = sg0.get("email") or "head.sales@indigothread.example"
        tok = env.csrf(h + f"/brief/{bid0}")
        r0 = env.client.post(
            h + f"/brief/{bid0}/recipients",
            data={"csrf": tok, "r_email": mail0, "r_name": sg0["name"], "back": f"/brief/{bid0}"},
            follow_redirects=False,
        )
        assert r0.status_code in (200, 303), r0.status_code
        with svc.sf() as s, tenant_scope(cid):
            from othor.briefs.models import Recipient

            rid0 = s.scalars(
                sa.select(Recipient.id).where(Recipient.brief_id == bid0, Recipient.email == mail0)
            ).one()
        r0 = env.client.post(
            h + f"/brief/{bid0}/recipients/{rid0}/remove",
            data={"csrf": env.csrf(h + f"/brief/{bid0}"), "back": f"/brief/{bid0}"},
            follow_redirects=False,
        )
        assert r0.status_code in (200, 303), r0.status_code
    # With her off, the next suggestion is a person in the company with no brief: the Head of
    # Finance (an invented sample person), signed up as an admin, as People would add her.
    from othor.core.models import AppUser, Membership
    from othor.core.tenancy import system_scope

    with svc.sf() as s, system_scope("preview"):
        u = AppUser(email="lt@indigothread.example", name="Leela Tandon")
        s.add(u)
        s.flush()
        s.add(Membership(company_id=cid, user_id=u.id, role="admin"))
        s.commit()

    # a brief whose suggestion names no one the research notes keep out of posts
    views = {i: _view(svc, cid, i) for i in ids}
    for v in views.values():
        print("brief", v["brief"], "suggestion", v["suggestion"])
    bid = next(
        (i for i, v in views.items() if v["suggestion"] and "Priya" not in v["suggestion"]["name"]),
        ids[0],
    )
    before = views[bid]
    sg = before["suggestion"] or {}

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

    def shoot(path: str, name: str, signed_in: bool = True, click: str | None = None) -> None:
        with sync_playwright() as pw:
            b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            for tag, vp in (("1440", (1440, 1000)), ("390", (390, 844))):
                ctx = b.new_context(
                    viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2
                )
                if signed_in:
                    ctx.add_cookies(cookies())  # type: ignore[arg-type]
                pg = ctx.new_page()
                pg.goto(app + path, wait_until="networkidle")
                pg.wait_for_timeout(700)
                pg.screenshot(path=str(RAW / f"{name}-{tag}.png"), full_page=False)
                if click:
                    loc = pg.get_by_text(click, exact=False).first
                    if loc.count():
                        loc.click()
                        pg.wait_for_timeout(1200)
                        pg.screenshot(path=str(RAW / f"{name}-open-{tag}.png"), full_page=False)
                ctx.close()
            b.close()

    try:
        shoot(f"/brief/{bid}?panel=share", "share")

        # the suggestion added through the app's own route, as Share's Add does
        email = sg.get("email") or sg["name"].split()[0].lower() + "@indigothread.example"
        tok = env.csrf(h + f"/brief/{bid}")
        r = env.client.post(
            h + f"/brief/{bid}/recipients",
            data={
                "csrf": tok,
                "r_email": email,
                "r_name": sg.get("name", ""),
                "via": "share",
                "suggested": sg.get("kind", ""),
                "back": f"/brief/{bid}?panel=share",
            },
            follow_redirects=False,
        )
        assert r.status_code in (200, 303), r.status_code
        after = _view(svc, cid, bid)
        shoot(f"/brief/{bid}?panel=share", "share-added")

        # the 06:00 email, by the app's own delivery; the new recipient's read-only link
        with svc.sf() as s, tenant_scope(cid):
            out = delivery.deliver_brief(
                s, svc.settings, svc.key, svc.relay, s.get(Company, cid), bid, DAY, SIX
            )
        m = next(x for x in reversed(env.relay.outbox) if x.to == email)
        o = re.search(r"https://indigothread\.othor\.localhost(/l/[\w-]+)", m.text)
        assert o, "no read-only link in the email"
        shoot(o.group(1), "link", signed_in=False, click=CLICK)
        page = env.client.get(h + o.group(1), cookies={})
        data = {
            "night": str(DAY),
            "source": "tests/ui/preview_blog_18dec_share.py: the sample night of 1 Nov 2026, no "
            "model; the suggestion added through the app's route; the 06:00 email by the app's "
            "own delivery",
            "before": before,
            "after": after,
            "sent": out.sent,
            "email_subject": m.subject,
            "open_days": links.TTL[OPEN].days,
            "unsubscribe_days": links.TTL[UNSUBSCRIBE].days,
            "reissue_max_days": links.REISSUE_MAX_AGE.days,
            "reissue_per_day": links.REISSUE_PER_DAY,
            "once_per_day": share.ONCE_PER_DAY,
            "link_page_has_query": ">Query<" in page.text,
            "link_page_has_share": ">Share<" in page.text,
        }
    finally:
        server.should_exit = True
        th.join(5)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n")
    print(json.dumps(data, indent=1, ensure_ascii=False, default=str))
