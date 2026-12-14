# SPDX-License-Identifier: Apache-2.0
"""Out and back in, with no model (U2, U4): an exported document uploaded unchanged gives an
empty list (Markdown, Word and PDF); a fixture of edits gives exactly the rows expected, with
before → after computed by code."""

from __future__ import annotations

import io

import pytest

from tests.unit.bm_document.helpers import (
    drop_entry,
    entry_of,
    export,
    ref_of,
    rows,
    set_field,
    upload,
)


@pytest.mark.parametrize("fmt_", ["md", "docx", "pdf"])
def test_unchanged_gives_no_rows(bm, settings, fmt_):
    doc, data = export(bm, settings, fmt_)
    imp = upload(bm, settings, f"Business Model.{fmt_}", data)
    assert imp.status == "ready"
    assert imp.doc_id == doc.doc_id
    assert rows(imp) == [], [(r["ref"], r["kind"], r["diffs"]) for r in rows(imp)]
    assert imp.rows["notes"]["matched"] == len(doc.entries())


def _edited(doc, md: str) -> str:
    g = ref_of(doc, "goal", "fy27_net_revenue")
    md = set_field(md, g, "Target", "at least ₹65 Cr for the financial year")
    md = set_field(md, g, "Where it stands · worked out", "certain")  # left out
    es = ref_of(doc, "metric", "export_share")
    md = set_field(md, es, "Good when", "between 35% and 45%")
    rr = ref_of(doc, "metric", "returns_rate")
    md = set_field(md, rr, "Broken down by", "Plant, Customer")
    o = ref_of(doc, "owner", "arjun")
    md = set_field(md, o, "Owns", "Dispatch time, Coimbatore, Returns rate")
    w = ref_of(doc, "vocabulary", "customer")
    md = set_field(md, w, "Means", "The billing entity in erp_db, never the buyer contact.")
    md = drop_entry(md, ref_of(doc, "known_pattern", "skarfab_pause"))
    s1 = next(e.ref for e in doc.entries() if e.type == "proposal")
    md = set_field(md, s1, "Your answer", "No")
    md = md.replace(
        "## 3 · Numbers",
        "### G9 · Orders at least 1,400 a month\n- Number: Orders\n- Target: at least 1,400\n"
        "- By: 31 Mar 2027\n\n## 3 · Numbers",
    )
    return md


def test_edits_give_the_exact_rows(bm, settings):
    doc, data = export(bm, settings, "md")
    md = _edited(doc, data.decode())
    imp = upload(bm, settings, "Indigo Thread Business Model v1 (edited).md", md.encode())
    got = {(r["ref"], r["kind"]): r for r in rows(imp)}
    g = ref_of(doc, "goal", "fy27_net_revenue")
    r = got[(g, "change")]
    assert r["diffs"] == [
        {
            "label": "Target",
            "before": "at least ₹60 Cr for the financial year",
            "after": "at least ₹65 Cr for the financial year",
        }
    ]
    body = r["act"]["changes"][0]["body"]
    assert body["target"] == "650000000" and body["direction"] == "at_least"
    es = got[(ref_of(doc, "metric", "export_share"), "change")]
    b = es["act"]["changes"][0]["body"]
    assert (b["good_when"], b["good_low"], b["good_high"], b["good_by"]) == (
        "range",
        "0.35",
        "0.45",
        "you",
    )
    rr = got[(ref_of(doc, "metric", "returns_rate"), "change")]
    assert rr["act"]["changes"][0]["body"]["breakdowns"] == ["plant", "customer"]
    ow = got[(ref_of(doc, "owner", "arjun"), "change")]
    assert ow["act"]["changes"][0]["body"]["areas"] == [
        "dispatch_time",
        "Coimbatore",
        "returns_rate",
    ]
    assert (ref_of(doc, "vocabulary", "customer"), "change") in got
    pat = got[(ref_of(doc, "known_pattern", "skarfab_pause"), "remove")]
    assert pat["ticked"] and pat["act"]["changes"][0]["op"] == "retire"
    s1 = next(e.ref for e in doc.entries() if e.type == "proposal")
    assert got[(s1, "decline")]["act"]["proposal"]["accept"] is False
    add = got[("G9", "add")]
    assert add["act"]["changes"][0]["body"]["metric"] == "orders"
    assert add["act"]["changes"][0]["body"]["target"] == "1400"
    assert "Orders" in add["after"]
    # the worked-out line was left out, and said so
    assert imp.rows["notes"]["worked"] == [g]
    assert imp.rows["notes"]["model"] is None  # code read every edit: no model needed
    # #178: the goal's name follows its new target, on its own ticked row
    assert got[(g, "rename")]["lines"] == [
        "Name: ₹60 Cr net revenue in FY27, by 31 Mar → ₹65 Cr net revenue in FY27, by 31 Mar"
    ]
    assert len(got) == 9, sorted(got)


def test_word_edits_read_the_same(bm, settings):
    """A Word file edited in Word: its paragraphs read as the Markdown's lines."""
    from docx import Document

    doc, data = export(bm, settings, "docx")
    d = Document(io.BytesIO(data))
    g = ref_of(doc, "goal", "fy27_net_revenue")
    inside = False
    for p in d.paragraphs:
        if p.text.startswith(f"{g} · "):
            inside = True
        elif inside and p.text.startswith("Target:"):
            for run in p.runs[1:]:
                run.text = ""
            p.runs[-1].text = "at least ₹65 Cr for the financial year"
            break
    buf = io.BytesIO()
    d.save(buf)
    imp = upload(bm, settings, "edited.docx", buf.getvalue())
    assert [(r["ref"], r["kind"]) for r in rows(imp)] == [(g, "change"), (g, "rename")]


def test_entry_text_is_found(bm, settings):
    doc, data = export(bm, settings, "md")
    assert "- Target:" in entry_of(data.decode(), ref_of(doc, "goal", "dso_under_45"))
