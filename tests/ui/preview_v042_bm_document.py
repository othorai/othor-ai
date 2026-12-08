# SPDX-License-Identifier: Apache-2.0
"""Previews of the built 0.42 screens (the Business Model as a document). Dev only, run by hand
(needs `make dev && make seed`):

    .venv/bin/python -m pytest tests/ui/preview_v042_bm_document.py -s -p no:cacheprovider \
        -p no:xdist -o addopts=""

The sample's 1 Nov night, served for real; the document is downloaded from the page, edited as an
owner would, and uploaded through the panel's own file input. Desktop (1440) and phone (390) into
~/Desktop/othor-preview/v0.42/bm-document/, with the downloaded PDF, Word and text files.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from othor.core.tenancy import tenant_scope
from othor.ontology import service
from tests.ui.preview_v032_chat13_bm24 import _serve
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path.home() / "Desktop" / "othor-preview" / "v0.42" / "bm-document"


def _entry(md: str, ref: str) -> str:
    m = re.search(rf"^### {ref} · .*?(?=^### |^## |\Z)", md, re.S | re.M)
    assert m, ref
    return m.group(0)


def _set(md: str, ref: str, label: str, value: str) -> str:
    block = _entry(md, ref)
    new = re.sub(rf"^- {re.escape(label)}:.*$", f"- {label}: {value}", block, flags=re.M)
    return md.replace(block, new)


def _ref(md: str, title: str) -> str:
    m = re.search(rf"^### ([A-Z]\d+) · {re.escape(title)}", md, re.M)
    assert m, title
    return m.group(1)


def _edited(md: str) -> str:
    md = _set(
        md, _ref(md, "₹60 Cr net revenue"), "Target", "at least ₹65 Cr for the financial year"
    )
    md = _set(md, _ref(md, "₹60 Cr net revenue"), "Where it stands · worked out", "on track")
    md = _set(md, _ref(md, "DSO under 45 days"), "Target", "at most 42 days")
    md = _set(md, _ref(md, "Export share"), "Good when", "between 35% and 45%")
    md = _set(md, _ref(md, "Returns rate"), "Broken down by", "Plant, Customer")
    md = _set(md, _ref(md, "Aditya Naik"), "Owns", "Dispatch time, Coimbatore, Returns rate")
    pair = re.search(r"^### (R\d+) · .*\n- Rule: Freight moves with metres dispatched", md, re.M)
    assert pair
    md = _set(md, pair.group(1), "Rule", "Freight per metre leads metres dispatched by a month")
    md = md.replace(_entry(md, _ref(md, "Skarfab paused orders until 1 Dec (EU audit)")), "")
    md = md.replace(
        "## 9 · Watches",
        "### W9 · Sample dispatch\n- Means: A dispatch with an item code ending in “-S”, sent "
        "free, never invoiced\n\n## 9 · Watches",
    )
    s = re.search(r"^### (S\d+) · ", md, re.M)
    if s:
        md = _set(md, s.group(1), "Your answer", "No")
    return md


def _own() -> str:
    return (
        "Our pricing note\n\n## 2 · Goals\n\n### Gross margin per metre above ₹42\n"
        "- Target: at least ₹45 a metre\n\nWe want exports to stay at 40% or more this year.\n"
    )


def _too_many() -> str:
    words = "\n".join(f"### Word {i}\n- Means: a word we use, number {i}\n" for i in range(205))
    return f"Our glossary\n\n## 8 · Names and words\n\n{words}"


def _shoot(app: str, cookies: list[dict[str, str]], svc: Any, cid: Any) -> None:
    from playwright.sync_api import sync_playwright

    files = OUT / "files"
    files.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
        for width, tag in ((1440, "1440"), (390, "390")):
            ctx = br.new_context(
                viewport={"width": width, "height": 900},
                device_scale_factor=2,
                accept_downloads=True,
            )
            ctx.add_cookies(cookies)  # type: ignore[arg-type]
            pg = ctx.new_page()
            errors: list[str] = []
            pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))

            def shot(name: str, full: bool = False, pg: Any = pg, tag: str = tag) -> None:
                pg.wait_for_timeout(500)
                pg.screenshot(path=str(OUT / f"{name}-{tag}.png"), full_page=full)

            pg.goto(app + "/ontology?tab=business", wait_until="networkidle")
            pg.click("#app-actions summary")
            shot("01-menu")
            # the three downloads, from the menu's own links
            for label, ext in (
                ("Download as PDF", "pdf"),
                ("Download to edit · Word", "docx"),
                ("Download to edit · text", "md"),
            ):
                if not pg.locator("#app-actions details[open]").count():
                    pg.click("#app-actions summary")
                with pg.expect_download() as d:
                    pg.click(f"text={label}")
                d.value.save_as(str(files / f"Indigo Thread · Business Model.{ext}"))
            md = (files / "Indigo Thread · Business Model.md").read_text()
            pg.goto(app + "/ontology?tab=business", wait_until="networkidle")
            pg.click("#app-actions summary")
            pg.click("text=Update from a document")
            pg.wait_for_selector("#bm-file", state="attached")
            shot("03-upload")
            # a later page edit, so the list names a conflict
            with svc.sf() as s, tenant_scope(cid):
                rec = next(r for r in service.active(s, ["goal"]) if r.key == "dso_under_45")
                service.apply(
                    s,
                    [service.put("goal", rec.key, {**rec.body, "target": "50"})],
                    actor="preview",
                    reason="preview: on the page",
                )
                s.commit()
            edited = files / "Indigo Thread Business Model (edited).md"
            edited.write_text(_edited(md))

            # the reading state: the upload held for a moment so it shows
            def slow(route: Any, pg: Any = pg) -> None:
                pg.wait_for_timeout(2500)
                route.continue_()

            pg.route("**/ontology/document", slow)
            pg.set_input_files("#bm-file", str(edited))
            pg.wait_for_timeout(600)
            shot("03b-reading")
            pg.wait_for_selector("text=to apply", timeout=60000)
            pg.unroute("**/ontology/document")
            shot("04-changes")
            pg.locator("aside.panel .pane-body").evaluate("e => e.scrollTo(0, 99999)")
            shot("04-changes-end")
            pg.click("button[data-tick-label]")
            pg.wait_for_selector("text=from your document", timeout=60000)
            shot("05-applied")
            pg.click(".toast button:has-text('Undo')")
            pg.wait_for_selector("text=puts back everything", timeout=60000)
            shot("06-undone")
            for name, fname, body, wait in (
                (
                    "06-nothing-to-change",
                    "Indigo Thread · Business Model.md",
                    md,
                    "matches the Business Model",
                ),
                ("06-own-document", "Our pricing note.md", _own(), "not made by Othor AI"),
                ("06-not-a-file", "targets.numbers", "1,2,3", "isn’t a file Othor AI reads"),
                ("06-too-many", "Our glossary.md", _too_many(), "more than one list can hold"),
            ):
                f2 = files / fname
                f2.write_text(body)
                pg.goto(app + "/ontology?panel=document", wait_until="networkidle")
                pg.set_input_files("#bm-file", str(f2))
                pg.wait_for_selector(f"text={wait}", timeout=60000)
                busy = pg.evaluate(
                    "() => [...document.querySelectorAll('[data-busy-line]')].map(e => e.hidden)"
                )
                print(name, "busy lines hidden:", busy)
                shot(name)
            pg.goto(app + "/ontology?panel=document", wait_until="networkidle")
            shot("06-list-waiting")
            assert not errors, errors
            ctx.close()
            # put the night back for the phone pass
            with svc.sf() as s, tenant_scope(cid):
                rec = next(r for r in service.active(s, ["goal"]) if r.key == "dso_under_45")
                service.apply(
                    s,
                    [service.put("goal", rec.key, {**rec.body, "target": "45"})],
                    actor="preview",
                    reason="preview: back",
                )
                s.commit()
        br.close()


def test_preview_v042_bm_document(night) -> None:  # noqa: F811
    env, _h, cid, _rid, svc = night
    OUT.mkdir(parents=True, exist_ok=True)
    with _serve(env.app, env.client) as (app, cookies):
        _shoot(app, cookies, svc, cid)
