# SPDX-License-Identifier: Apache-2.0
"""The Business Model as a document on the page (0.42, previews 01–06), on the steady-state night
of Sun 1 Nov 2026: the ⋯ menu's four entries, the downloads (headers, the run's stored values),
the upload panel, an edited document's list in place, Apply with its toast and Undo, the panel's
other states; another company's list is a 404, CSRF is required, a member who isn't an admin is
refused. Needs `make dev && make seed`."""

from __future__ import annotations

import re

import sqlalchemy as sa

from othor.core.models import Membership
from othor.core.tenancy import system_scope, tenant_scope
from othor.ontology import service
from othor.ontology.models import BmImport
from tests.web.conftest import Env
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _upload(env: Env, h: str, name: str, data: bytes, csrf: bool = True):
    tok = env.csrf(h + "/ontology")
    return env.client.post(
        h + "/ontology/document",
        data={"csrf": tok} if csrf else {},
        files={"file": (name, data, "text/markdown")},
        follow_redirects=False,
    )


def _post(env: Env, h: str, path: str, data: dict | None = None):
    tok = env.csrf(h + "/ontology")
    return env.client.post(h + path, data={"csrf": tok, **(data or {})}, follow_redirects=False)


def test_menu_downloads_and_the_upload_panel(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    page = env.client.get(h + "/ontology").text
    for text in (
        "As a document",
        "Download as PDF",
        "To read, print or share",
        "Download to edit · Word",
        "Download to edit · text",
        "Update from a document",
    ):
        assert text in page, text
    for f, kind in (
        ("pdf", "application/pdf"),
        ("md", "text/markdown"),
        ("docx", "application/vnd.openxmlformats"),
    ):
        r = env.client.get(h + f"/ontology/document.{f}")
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind)
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert "attachment;" in r.headers["content-disposition"]
    md = env.client.get(h + "/ontology/document.md").text
    assert md.startswith("# How Othor AI understands Indigo Thread Co.")
    assert "- Latest · worked out: " in md  # the run's stored values
    assert "- Where it stands · worked out: " in md
    panel = env.client.get(h + "/ontology?panel=document").text
    for text in (
        "Update from a document",
        "Drop your document here",
        "Choose a file",
        "Word, PDF, Markdown or text · up to 5 MB",
        "No document yet?",
        "This Business Model, ready to edit",
    ):
        assert text in panel, text
    assert re.search(r"v\d+ · \d+ entries, with Othor AI’s \d+ suggestions? and \d+ open", panel)


def test_upload_apply_and_undo_in_place(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    md = env.client.get(h + "/ontology/document.md").text
    g = re.search(r"^### (G\d+) · ₹60 Cr net revenue", md, re.M).group(1)
    block = re.search(rf"^### {g} · .*?(?=^### )", md, re.S | re.M).group(0)
    md = md.replace(
        block,
        re.sub(
            r"^- Target:.*$", "- Target: at least ₹65 Cr for the financial year", block, flags=re.M
        ),
    )
    r = _upload(env, h, "Indigo Thread Business Model (edited).md", md.encode())
    assert r.status_code == 303 and "panel=document" in r.headers["location"]
    panel = env.client.get(h + r.headers["location"]).text
    # the new target, and the goal's name following it on its own ticked row (#178)
    assert "2 changes</b> to apply" in panel
    assert "at least ₹60 Cr for the financial year" in panel
    assert "at least ₹65 Cr for the financial year" in panel
    assert "₹65 Cr net revenue in FY27, by 31 Mar" in panel
    assert "Apply 2 changes" in panel and "made from v" in panel
    with svc.sf() as s, tenant_scope(cid):
        imp = s.scalars(sa.select(BmImport)).one()
        before = service.current_number(s)
        rids = [x["id"] for x in imp.rows["rows"]]
        assert [x["kind"] for x in imp.rows["rows"]] == ["change", "rename"]
    r = _post(env, h, f"/ontology/document/{imp.id}/apply", {"row": rids})
    assert r.status_code == 303 and r.headers["location"] == f"/ontology?doc_done={imp.id}"
    page = env.client.get(h + r.headers["location"]).text
    assert f"Business Model v{before + 1} · 2 changes from your document" in page
    with svc.sf() as s, tenant_scope(cid):
        goal = next(x for x in service.active(s, ["goal"]) if x.key == "fy27_net_revenue")
        assert goal.body["target"] == "650000000"
        assert goal.body["name"] == "₹65 Cr net revenue in FY27, by 31 Mar"
    assert f"/ontology/document/{imp.id}/undo" in page
    r = _post(env, h, f"/ontology/document/{imp.id}/undo")
    assert r.status_code == 303
    panel = env.client.get(h + r.headers["location"]).text
    assert f"Business Model v{before + 2} puts back everything" in panel
    with svc.sf() as s, tenant_scope(cid):
        goal = next(x for x in service.active(s, ["goal"]) if x.key == "fy27_net_revenue")
        assert goal.body["target"] == "600000000"
        assert goal.body["name"] == "₹60 Cr net revenue in FY27, by 31 Mar"


def test_states_and_guards(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    md = env.client.get(h + "/ontology/document.md").content
    r = _upload(env, h, "same.md", md)
    panel = env.client.get(h + r.headers["location"]).text
    assert "Your document matches the Business Model." in panel
    r = _upload(env, h, "targets.numbers", b"x")
    panel = env.client.get(h + r.headers["location"]).text
    assert "“targets.numbers” isn’t a file Othor AI reads." in panel
    assert _upload(env, h, "x.md", md, csrf=False).status_code == 403
    assert (
        env.client.get(
            h + "/ontology?panel=document&import=00000000-0000-0000-0000-000000000000"
        ).status_code
        == 404
    )
    with svc.sf() as s, system_scope("test"):
        m = s.scalars(sa.select(Membership).where(Membership.company_id == cid)).first()
        m.role = "member"
        s.commit()
    # Members 2.0: refused (outside a member's allow-list: 404)
    assert env.client.get(h + "/ontology/document.pdf").status_code in (403, 404)
    assert "Download as PDF" not in env.client.get(h + "/ontology").text


def test_words_pdf_from_the_menu(night):  # noqa: F811
    """One word, many ways to say it (owner, 6 Dec 2026): the ⋯ menu's item for an admin, the
    PDF with its file name and one event; a member gets what the other downloads give them."""
    from othor.core.models import Event

    env, h, cid, _rid, svc = night
    page = env.client.get(h + "/ontology").text
    assert "Words Othor AI uses" in page and 'href="/ontology/words.pdf" download' in page
    r = env.client.get(h + "/ontology/words.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    cd = r.headers["content-disposition"]
    assert cd.startswith('attachment; filename="Indigo Thread Co. - Words Othor AI uses.pdf"')
    assert "filename*=UTF-8''Indigo%20Thread%20Co.%20%C2%B7%20Words%20Othor%20AI%20uses.pdf" in cd
    assert r.headers["cache-control"] == "private, no-store"
    with svc.sf() as s, tenant_scope(cid):
        ev = s.scalars(sa.select(Event).where(Event.action == "ontology.words_exported")).all()
        assert len(ev) == 1 and ev[0].after["format"] == "pdf"
    with svc.sf() as s, system_scope("test"):
        m = s.scalars(sa.select(Membership).where(Membership.company_id == cid)).first()
        m.role = "member"
        s.commit()
    doc = env.client.get(h + "/ontology/document.pdf").status_code
    assert doc in (403, 404)
    assert env.client.get(h + "/ontology/words.pdf").status_code == doc
    assert "Words Othor AI uses" not in env.client.get(h + "/ontology").text
