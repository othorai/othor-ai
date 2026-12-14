# SPDX-License-Identifier: Apache-2.0
"""Apply and Undo (U5, U6): the ticked rows become one Business Model version, with the watches
stopped and started, a question answered and a suggestion decided in the same transaction, and
the events; Undo puts every record back, the watches as they were, the question and the
suggestion open again. An unticked row changes nothing."""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

from othor.bm_document import flow
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine import watches as wt
from othor.engine.models import Proposal, Watch
from othor.ontology import service
from othor.ontology.models import BmImport, Question
from tests.unit.bm_document.conftest import TODAY
from tests.unit.bm_document.helpers import (
    KEY,
    NOW,
    drop_entry,
    export,
    ref_of,
    rows,
    set_field,
    upload,
)
from tests.unit.ontology.conftest import OWNER


def _setup(bm):
    with bm.sf() as s, tenant_scope(bm.cid):
        wt.create(
            s,
            label="DSO",
            indicator={"kind": "value", "metric": "dso"},
            threshold="50",
            direction="above",
            owner_name="Leela Tandon",
            since=dt.date(2026, 11, 1),
            actor=OWNER,
        )
        s.add(
            Question(
                text="Is the quarter-end push on the same days every year?",
                why="",
                kind="pattern",
                subject={"pattern": "quarter_end_push"},
                quick_replies=["Yes, every year", "No, the dates change"],
                fingerprint="q:qe",
                status="open",
            )
        )
        s.commit()


def _bodies(bm):
    with bm.sf() as s, tenant_scope(bm.cid):
        return {(r.type, r.key): dict(r.body) for r in service.active(s)}


def test_apply_one_version_then_undo(bm, settings):
    _setup(bm)
    before = _bodies(bm)
    doc, data = export(bm, settings, "md")
    md = data.decode()
    md = set_field(
        md,
        ref_of(doc, "goal", "fy27_net_revenue"),
        "Target",
        "at least ₹65 Cr for the financial year",
    )
    md = set_field(md, ref_of(doc, "metric", "returns_rate"), "Owner", "Aditya Naik")
    md = drop_entry(md, ref_of(doc, "known_pattern", "skarfab_pause"))
    md = set_field(
        md,
        ref_of(doc, "watch", next(e.key for e in doc.entries() if e.type == "watch")),
        "Tell me when",
        "it goes above 55 days",
    )
    s1 = next(e.ref for e in doc.entries() if e.type == "proposal")
    md = set_field(md, s1, "Your answer", "no")
    q = next(e for e in doc.entries() if e.type == "question" and "quarter" in e.title)
    md = set_field(md, q.ref, "Your answer", "Yes")
    md = set_field(md, ref_of(doc, "metric", "net_revenue"), "Means", "Net of everything")
    imp = upload(bm, settings, "edited.md", md.encode())
    all_rows = rows(imp)
    leave = next(r["id"] for r in all_rows if r["ref"] == ref_of(doc, "metric", "net_revenue"))
    ticked = {r["id"] for r in all_rows if r["ticked"]} - {leave}
    assert len(ticked) == 7  # the goal's new target, and its name following it (#178)
    with bm.sf() as s, tenant_scope(bm.cid):
        imp = s.get(BmImport, imp.id)
        company = bm.company(s)
        v = flow.apply(s, settings, KEY, company, imp, ticked, actor=OWNER, now=NOW, today=TODAY)
        s.commit()
        assert v is not None and v.number == 2
        assert service.current_number(s) == 2  # one version
        assert imp.status == "applied" and imp.version_applied == 2
    after = _bodies(bm)
    assert after[("goal", "fy27_net_revenue")]["target"] == "650000000"
    assert after[("goal", "fy27_net_revenue")]["name"] == "₹65 Cr net revenue in FY27, by 31 Mar"
    assert "returns_rate" in after[("owner", "arjun")]["areas"]
    assert all(
        "returns_rate" not in b.get("areas", [])
        for (t, k), b in after.items()
        if t == "owner" and k != "arjun"
    )
    assert ("known_pattern", "skarfab_pause") not in after
    assert after[("known_pattern", "quarter_end_push")]["confirmed"] is True
    assert after[("metric", "net_revenue")] == before[("metric", "net_revenue")]  # unticked
    with bm.sf() as s, tenant_scope(bm.cid):
        live = s.scalars(sa.select(Watch).where(Watch.stopped_at.is_(None))).all()
        assert [(w.threshold, w.direction) for w in live] == [("55", "above")]
        p = s.scalars(sa.select(Proposal)).one()
        assert p.status == "declined"
        qq = s.scalars(sa.select(Question).where(Question.fingerprint == "q:qe")).one()
        assert (qq.status, qq.answer_version) == ("answered", 2)
        acts = [e.action for e in s.scalars(sa.select(Event).order_by(Event.at))]
        for a in (
            "ontology.document_uploaded",
            "ontology.document_read",
            "ontology.document_applied",
            "watch.stopped",
            "watch.started",
            "question.answered",
            "proposal.declined",
        ):
            assert a in acts, a
        ev = s.scalars(sa.select(Event).where(Event.action == "ontology.document_applied")).one()
        assert ev.after["ticked"] == 7 and ev.after["unticked"] == 1
        assert "Net of everything" not in str([e.after for e in s.scalars(sa.select(Event))])

    with bm.sf() as s, tenant_scope(bm.cid):
        imp = s.get(BmImport, imp.id)
        nv = flow.undo(s, imp, actor=OWNER, now=NOW)
        s.commit()
        assert nv is not None and nv.number == 3
    assert _bodies(bm) == before
    with bm.sf() as s, tenant_scope(bm.cid):
        live = s.scalars(sa.select(Watch).where(Watch.stopped_at.is_(None))).all()
        assert [(w.threshold, w.direction) for w in live] == [("50", "above")]
        assert s.scalars(sa.select(Proposal)).one().status == "open"
        qq = s.scalars(sa.select(Question).where(Question.fingerprint == "q:qe")).one()
        assert qq.status == "open"
        ev = s.scalars(sa.select(Event).where(Event.action == "ontology.undone")).one()
        assert ev.after["import"] == str(imp.id)


def test_apply_redrafts_when_the_page_moved(bm, settings):
    doc, data = export(bm, settings, "md")
    md = set_field(data.decode(), ref_of(doc, "goal", "gm_per_metre"), "Target", "at least ₹45")
    imp = upload(bm, settings, "e.md", md.encode())
    with bm.sf() as s, tenant_scope(bm.cid):
        service.apply(
            s,
            [service.put("business_fact", "x", {"text": "New", "kind": "other"})],
            actor=OWNER,
            reason="page",
        )
        s.commit()
    with bm.sf() as s, tenant_scope(bm.cid):
        imp = s.get(BmImport, imp.id)
        try:
            flow.apply(
                s, settings, KEY, bm.company(s), imp, {"r1"}, actor=OWNER, now=NOW, today=TODAY
            )
            raise AssertionError("expected a redraft")
        except flow.Redrafted:
            pass
        s.commit()
        assert imp.version_at == 2 and imp.rows["notes"]["redrafted"]
        v = flow.apply(
            s, settings, KEY, bm.company(s), imp, {"r1"}, actor=OWNER, now=NOW, today=TODAY
        )
        s.commit()
        assert v is not None and v.number == 3


def test_the_seven_days(bm, settings):
    _doc, data = export(bm, settings, "md")
    imp = upload(bm, settings, "e.md", data)
    path = settings.uploads_dir(bm.cid) / "bm_document" / imp.storage_path
    assert path.exists() and data not in path.read_bytes()  # stored encrypted
    assert flow.expire_all(bm.sf, settings, NOW + dt.timedelta(days=6)) == 0
    assert flow.expire_all(bm.sf, settings, NOW + dt.timedelta(days=7, minutes=1)) == 1
    assert not path.exists()
    with bm.sf() as s, tenant_scope(bm.cid):
        assert s.get(BmImport, imp.id).status == "expired"
