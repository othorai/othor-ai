# SPDX-License-Identifier: Apache-2.0
"""The Business Model as a document, out and back in, for the blog post of Mon 4 Jan 2027, 09:00.
Dev only, by hand (needs `make dev && make seed`):

    .venv/bin/python -m pytest tests/ui/capture_blog_4jan_b_document.py -s -o addopts=""

On the sample company's 1 Nov 2026 night, no model: the document is downloaded, counted, marked up
the way a finance head would, and uploaded through the page's own form. The counts and the list of
changes go to tests/ui/blog_4jan_b_document.json; the PDF and the panel (desktop and phone, 2x) to
OTHOR_BLOG_SHOTS, a folder, when it is set."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.ontology.models import BmImport
from tests.ui.preview_v042_bm_document import _entry, _ref, _set
from tests.ui.shots_sweep_061 import _cookies, _serve
from tests.web.conftest import BASE
from tests.web.test_bm_document_web import _upload
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path(__file__).with_name("blog_4jan_b_document.json")
NAME = "Indigo Thread Business Model (Leela).md"


def number(md: str, title: str) -> str:
    """A number's own id: a goal can start with the same words."""
    m = re.search(rf"^### (N\d+) · {re.escape(title)}$", md, re.M)
    assert m, title
    return m.group(1)


def marked_up(md: str) -> str:
    """Eight marks that count, and one that doesn't: two wrong units, two missing owners, a
    missing meaning, a goal, a suggestion declined, a question answered; and a worked out line,
    which can't be changed."""
    md = _set(md, _ref(md, "Orders by segment"), "Unit", "a count, by day")
    md = _set(md, _ref(md, "Win rate"), "Unit", "%, by month")
    md = _set(md, _ref(md, "Freight per metre"), "Owner", "Aditya Naik")
    md = _set(md, _ref(md, "Rebates"), "Means", "Year-end rebates to dealers, booked monthly")
    md = _set(md, number(md, "Gross margin per metre"), "Owner", "Leela Tandon")
    md = _set(md, _ref(md, "DSO under 45 days"), "Target", "at most 42 days")
    md = _set(md, _ref(md, "DSO under 45 days"), "Where it stands · worked out", "on track")
    md = _set(md, _ref(md, "Invoiced line value gives"), "Your answer", "No")
    md = _set(md, _ref(md, "Which system is right"), "Your answer", "erp_db is right")
    return md


def test_capture(night: Any) -> None:  # noqa: F811
    env, h, cid, _rid, svc = night
    md = env.client.get(h + "/ontology/document.md").text
    pdf = env.client.get(h + "/ontology/document.pdf").content
    part = re.search(r"^## 3 · Numbers(.*?)^## 4 ·", md, re.S | re.M)
    assert part
    nums = part.group(1).split("\n### ")[1:]
    blank = [n for n in nums if re.search(r"^- Means:\s*$", n, re.M)]
    alone = [n for n in nums if "- Owner: no one yet" in n]
    sections = re.findall(r"^\d+\. (.+?) \((\w)(\d+)(?:–\w(\d+))?\)", md, re.M)
    edited = marked_up(md)
    r = _upload(env, h, NAME, edited.encode())
    assert r.status_code == 303, r.status_code
    with svc.sf() as s, tenant_scope(cid):
        imp = s.scalars(sa.select(BmImport)).one()
        rows = imp.rows["rows"]
        rest = {k: v for k, v in imp.rows.items() if k != "rows"}
    OUT.write_text(
        json.dumps(
            {
                "entries": len(re.findall(r"^### ", md, re.M)),
                "sections": [[t, int(b or a)] for t, _, a, b in sections],
                "numbers": len(nums),
                "no_meaning": len(blank),
                "no_owner": len(alone),
                "neither": len([n for n in blank if n in alone]),
                "set_by": dict(Counter(re.findall(r"^- Set by: ([^·\n]+?) ·", md, re.M))),
                "orders_by_segment": _entry(md, _ref(md, "Orders by segment")),
                "win_rate": _entry(md, _ref(md, "Win rate")),
                "dso": _entry(md, _ref(md, "DSO")),
                "net_revenue": _entry(md, number(md, "Net revenue")),
                "rows": rows,
                "rest": rest,
            },
            indent=1,
            ensure_ascii=False,
            default=str,
        )
        + "\n"
    )
    folder = os.environ.get("OTHOR_BLOG_SHOTS")
    if not folder:
        return
    Path(folder, "document.pdf").write_bytes(pdf)
    Path(folder, "document.md").write_text(md)
    from playwright.sync_api import sync_playwright

    server, port = _serve(env.app)
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for w in (1440, 390):
            ctx = b.new_context(viewport={"width": w, "height": 1700}, device_scale_factor=2)
            ctx.add_cookies(_cookies(env.client))  # type: ignore[arg-type]
            pg = ctx.new_page()
            pg.goto(
                f"http://indigothread.{BASE}:{port}{r.headers['location']}",
                wait_until="networkidle",
            )
            pg.screenshot(path=f"{folder}/list-{w}.png")
            pg.locator("aside.panel").first.screenshot(path=f"{folder}/panel-{w}.png")
            ctx.close()
        b.close()
    server.should_exit = True
