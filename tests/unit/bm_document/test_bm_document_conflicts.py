# SPDX-License-Identifier: Apache-2.0
"""Conflicts are named, never resolved silently (U4; owner's answers 3 and 4, 27 Nov 2026):
changed on the page since the document was made → the newer page value kept, the row unticked;
a goal on a number the same document removes; a whole section missing → one unticked row and
nothing removed; removing a number other entries read → a Check row naming them, unticked."""

from __future__ import annotations

from othor.core.tenancy import tenant_scope
from othor.ontology import service
from tests.unit.bm_document.helpers import drop_entry, export, ref_of, rows, set_field, upload
from tests.unit.ontology.conftest import OWNER


def test_changed_on_the_page_since_keeps_the_page(bm, settings):
    doc, data = export(bm, settings, "md")
    g = ref_of(doc, "goal", "dso_under_45")
    with bm.sf() as s, tenant_scope(bm.cid):
        rec = next(r for r in service.active(s, ["goal"]) if r.key == "dso_under_45")
        service.apply(
            s,
            [service.put("goal", rec.key, {**rec.body, "target": "50"})],
            actor=OWNER,
            reason="on the page",
        )
        s.commit()
    md = set_field(data.decode(), g, "Target", "at most 42 days")
    (r,) = rows(upload(bm, settings, "edited.md", md.encode()))
    assert (r["kind"], r["ticked"]) == ("check", False)
    assert r["diffs"][0]["before"] == "at most 50 days"
    assert "Changed on the page to at most 50 days" in r["conflict"]
    assert "Left as at most 50 days; tick to use your document’s at most 42 days." in r["conflict"]


def test_a_goal_on_a_number_the_document_removes(bm, settings):
    doc, data = export(bm, settings, "md")
    md = data.decode()
    md = drop_entry(md, ref_of(doc, "metric", "dso"))
    md = set_field(md, ref_of(doc, "goal", "dso_under_45"), "By", "30 Jun 2027")
    got = {(r["ref"], r["kind"]): r for r in rows(upload(bm, settings, "e.md", md.encode()))}
    goal = got[(ref_of(doc, "goal", "dso_under_45"), "check")]
    assert not goal["ticked"]
    assert f"reads {ref_of(doc, 'metric', 'dso')}, which your document removes" in goal["conflict"]


def test_a_number_other_entries_read_is_a_check(bm, settings):
    doc, data = export(bm, settings, "md")
    md = drop_entry(data.decode(), ref_of(doc, "metric", "net_revenue"))
    (r,) = rows(upload(bm, settings, "e.md", md.encode()))
    assert (r["kind"], r["ticked"]) == ("check", False)
    text = " ".join(r["lines"])
    assert f"Your goal {ref_of(doc, 'goal', 'fy27_net_revenue')} reads it" in text
    assert "is worked out from it" in text


def test_a_whole_section_missing_is_left_as_it_is(bm, settings):
    _doc, data = export(bm, settings, "md")
    md = data.decode()
    start = md.index("## 7 · Known patterns")
    end = md.index("## 8 · ")
    md = md[:start] + md[end:]
    (r,) = rows(upload(bm, settings, "e.md", md.encode()))
    assert r["kind"] == "remove" and not r["ticked"]
    assert r["title"] == "Known patterns (4) aren’t in your document · left as they are"
    assert r["lines"] == ["Tick to remove all 4"]
    assert len(r["act"]["changes"]) == 4


def test_a_document_of_your_own_is_matched_by_name(bm, settings):
    text = (
        "Our pricing note\n\n## 2 · Goals\n\n### Gross margin per metre above ₹42\n"
        "- Target: at least ₹45 a metre\n\nSome other thoughts we had.\n"
    )
    imp = upload(bm, settings, "pricing note.md", text.encode())
    assert imp.rows["notes"]["own"] is True
    (r, ren, chat) = rows(imp)
    assert r["kind"] == "change" and r["act"]["changes"][0]["body"]["target"] == "45"
    assert ren["kind"] == "rename"  # #178: the name follows its target
    assert ren["act"]["changes"][0]["body"]["name"] == "Gross margin per metre above ₹45"
    assert chat["kind"] == "chat"  # the rest needs the model; none here
    assert imp.rows["notes"]["model"] is False
