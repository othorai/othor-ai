# SPDX-License-Identifier: Apache-2.0
"""The Business Model document's content (D1, D2) and its three writers (D3–D5): sections and
stable entry numbers, whose each entry is, suggestions and questions with an answer line; no row
value, SQL or secret; the same Business Model on the same day gives the same bytes."""

from __future__ import annotations

import io
import re

import sqlalchemy as sa

from othor.bm_document import build as b
from othor.bm_document import write
from othor.core.tenancy import tenant_scope
from othor.ontology import service
from othor.ontology.models import BmRef
from tests.unit.bm_document.conftest import TODAY
from tests.unit.ontology.conftest import OWNER


def _doc(bm, settings):
    with bm.sf() as s, tenant_scope(bm.cid):
        d = b.build(s, settings, bm.company(s), TODAY)
        s.commit()
    return d


def test_sections_ids_and_set_by(bm, settings):
    d = _doc(bm, settings)
    assert [s.prefix for s in d.sections] == list("BGNDROPWTSQ")
    assert d.title == "How Othor AI understands Indigo Thread Co."
    sec = {s.prefix: s for s in d.sections}
    assert [e.title for e in sec["B"].entries] == [
        "What the company does",
        "Financial year",
        "Problems worth reporting",
    ]
    assert [e.ref for e in sec["G"].entries] == ["G1", "G2", "G3"]
    assert len(sec["N"].entries) == 30 and sec["N"].entries[0].ref == "N1"
    net = next(e for e in sec["N"].entries if e.key == "net_revenue")
    fields = {f.label: f.value for f in net.fields}
    # the formula in names, each part with its own entry number
    refs = {e.key: e.ref for e in sec["N"].entries}
    assert f"Invoiced value ({refs['invoiced_value']})" in fields["Worked out as"]
    assert fields["Owner"].startswith("Leela Tandon (O")
    goal = sec["G"].entries[0]
    assert goal.set_by == ("you", "Yours", "from Board-review-Q2-FY27.pdf, slide 4")
    assert {f.label for f in goal.fields} >= {"Number", "Target", "By"}
    assert sec["S"].entries[0].fields[-1].blank and sec["Q"].entries[0].fields[-1].blank
    assert sec["S"].entries[0].ref == "S1" and sec["Q"].entries[0].ref == "Q1"


def test_no_row_values_sql_or_secrets(bm, settings):
    """Names and definitions only: no SQL, no connection details; the sample's customer names
    appear only as the Business Model's own key customers."""
    d = _doc(bm, settings)
    text = write.to_markdown(d).decode()
    assert "SELECT " not in text.upper()
    for bad in ("password", "postgresql://", "mysql://", "secret", "@"):
        assert bad not in text.lower(), bad


def _export(bm, settings, f):
    with bm.sf() as s, tenant_scope(bm.cid):
        got = write.export(s, settings, bm.company(s), f, actor=OWNER, today=TODAY)
        s.commit()
    return got


def test_the_same_day_gives_the_same_bytes(bm, settings):
    """Same version, same run, same day: the same document id and the same bytes, each format;
    each download is a bm_export row and an event with no content in it."""
    for f in ("md", "docx", "pdf"):
        (a, x), (c, y) = _export(bm, settings, f), _export(bm, settings, f)
        assert a.doc_id == c.doc_id
        assert x == y, f
    with bm.sf() as s, tenant_scope(bm.cid):
        from othor.core.models import Event

        evs = s.scalars(sa.select(Event).where(Event.action == "ontology.document_exported")).all()
        assert len(evs) == 6
        assert set(evs[0].after) == {"format", "version", "run", "entries", "document"}


def test_markdown_word_and_pdf_carry_the_document_id(bm, settings):
    d = _doc(bm, settings)
    md = write.to_markdown(d).decode()
    assert md.splitlines()[2] == f"<!-- othor-bm 1 · document {d.doc_id} · v1 -->"
    assert "### N1 · " in md and "- Your answer:" in md
    from docx import Document

    w = Document(io.BytesIO(write.to_docx(d)))
    assert w.core_properties.identifier == d.doc_id
    assert d.doc_id in w.sections[0].footer.paragraphs[0].text
    from othor.setup.parse import pdf_text

    text = pdf_text(write.to_pdf(d))
    assert d.doc_id in text
    assert re.search(r"N1 · ", text)


def test_markdown_escapes_the_owners_text(bm, settings):
    with bm.sf() as s, tenant_scope(bm.cid):
        service.apply(
            s,
            [
                service.put(
                    "business_fact", "note", {"text": "<script>x</script> & more", "kind": "other"}
                )
            ],
            actor=OWNER,
            reason="t",
        )
        s.commit()
    md = write.to_markdown(_doc(bm, settings)).decode()
    assert "<script>" not in md and "&lt;script&gt;" in md


def test_entry_numbers_are_stable_and_never_reused(bm, settings):
    d1 = _doc(bm, settings)
    refs1 = {(e.type, e.key): e.ref for e in d1.entries()}
    with bm.sf() as s, tenant_scope(bm.cid):
        pat = next(r for r in service.active(s, ["known_pattern"]) if r.key == "skarfab_pause")
        service.apply(s, [service.retire("known_pattern", pat.key)], actor=OWNER, reason="t")
        service.apply(
            s,
            [
                service.put(
                    "known_pattern",
                    "monsoon",
                    {
                        "name": "Monsoon slowdown",
                        "window": {"kind": "annual", "start": "07-01", "end": "08-15"},
                    },
                )
            ],
            actor=OWNER,
            reason="t",
        )
        s.commit()
    d2 = _doc(bm, settings)
    refs2 = {(e.type, e.key): e.ref for e in d2.entries()}
    gone = refs1[("known_pattern", "skarfab_pause")]
    assert ("known_pattern", "skarfab_pause") not in refs2
    assert gone not in refs2.values()  # a gap, never reused
    for k, v in refs2.items():
        if k in refs1:
            assert refs1[k] == v
    assert refs2[("known_pattern", "monsoon")] == "P5"
    with bm.sf() as s, tenant_scope(bm.cid):
        assert s.scalar(sa.select(sa.func.count()).select_from(BmRef).where(BmRef.ref == gone)) == 1


def test_another_company_numbers_its_own(bm, settings, two_companies):
    _doc(bm, settings)
    _cid, other = two_companies
    with bm.sf() as s, tenant_scope(other):
        assert s.scalar(sa.select(sa.func.count()).select_from(BmRef)) == 0
