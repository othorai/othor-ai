# SPDX-License-Identifier: Apache-2.0
"""More 0.42.1 fixes to the Business Model document: hours as a unit (#146), a goal's name that
follows its new target on upload (#178), and a multiple's range printed whole at both ends
(#174)."""

from __future__ import annotations

import datetime as dt

from othor.bm_document import build as b
from othor.bm_document import fields as fx
from tests.unit.bm_document.helpers import export, ref_of, rows, set_field, upload


def test_hours_is_a_unit_the_document_prints_and_reads():
    assert b.unit_text({"unit": "hours", "grain": "day"}) == "hours, by day"
    got = fx.parse_unit("hours, by day", {"unit": "days", "grain": "day"})
    assert got["unit"] == "hours" and got["grain"] == "day"


def test_a_multiple_range_prints_both_ends_as_multiples():
    body = {"unit": "ratio", "good_when": "range", "good_low": "2.2", "good_high": "3.6"}
    assert b.good_text(body) == "between 2.2× and 3.6×"
    share = {"unit": "ratio", "good_when": "range", "good_low": "0.35", "good_high": "0.45"}
    assert b.good_text(share) == "between 35% and 45%"  # a share as before
    hours = {"unit": "hours", "good_when": "range", "good_low": "18", "good_high": "26"}
    assert b.good_text(hours) == "between 18 hours and 26 hours"
    # read back to the same range
    back = fx.parse_good(b.good_text(body), {"unit": "ratio"}, dt.date(2026, 11, 27))
    assert (back["good_low"], back["good_high"]) == ("2.2", "3.6")


def test_a_new_target_renames_the_goal_in_its_own_untickable_row(bm, settings):
    doc, data = export(bm, settings, "md")
    g = ref_of(doc, "goal", "fy27_net_revenue")
    md = set_field(data.decode(), g, "Target", "at least ₹65 Cr for the financial year")
    imp = upload(bm, settings, "edited.md", md.encode())
    got = [r for r in rows(imp) if r["ref"] == g]
    assert [r["kind"] for r in got] == ["change", "rename"]
    ren = got[1]
    assert ren["ticked"] is True
    assert ren["lines"] == [
        "Name: ₹60 Cr net revenue in FY27, by 31 Mar → ₹65 Cr net revenue in FY27, by 31 Mar"
    ]
    body = ren["act"]["changes"][0]["body"]
    assert body["name"] == "₹65 Cr net revenue in FY27, by 31 Mar"


def test_unticking_the_rename_keeps_the_old_name(bm, settings):
    from othor.bm_document import flow
    from othor.core.tenancy import tenant_scope
    from othor.ontology import service
    from tests.unit.bm_document.conftest import TODAY
    from tests.unit.bm_document.helpers import KEY, NOW
    from tests.unit.ontology.conftest import OWNER

    doc, data = export(bm, settings, "md")
    g = ref_of(doc, "goal", "fy27_net_revenue")
    md = set_field(data.decode(), g, "Target", "at least ₹65 Cr for the financial year")
    imp = upload(bm, settings, "edited.md", md.encode())
    change = next(r["id"] for r in rows(imp) if r["ref"] == g and r["kind"] == "change")
    with bm.sf() as s, tenant_scope(bm.cid):
        imp = flow.get(s, str(imp.id))
        flow.apply(
            s, settings, KEY, bm.company(s), imp, {change}, actor=OWNER, now=NOW, today=TODAY
        )
        s.commit()
        body = next(r.body for r in service.active(s, ["goal"]) if r.key == "fy27_net_revenue")
    assert body["target"] == "650000000"
    assert body["name"] == "₹60 Cr net revenue in FY27, by 31 Mar"


def test_a_rename_alone_is_never_applied(bm, settings):
    """The rename follows its target: ticked without the target's row, nothing is renamed."""
    from othor.bm_document import flow
    from othor.core.tenancy import tenant_scope
    from othor.ontology import service
    from tests.unit.bm_document.conftest import TODAY
    from tests.unit.bm_document.helpers import KEY, NOW
    from tests.unit.ontology.conftest import OWNER

    doc, data = export(bm, settings, "md")
    g = ref_of(doc, "goal", "fy27_net_revenue")
    md = set_field(data.decode(), g, "Target", "at least ₹65 Cr for the financial year")
    imp = upload(bm, settings, "edited.md", md.encode())
    ren = next(r["id"] for r in rows(imp) if r["ref"] == g and r["kind"] == "rename")
    with bm.sf() as s, tenant_scope(bm.cid):
        imp = flow.get(s, str(imp.id))
        flow.apply(s, settings, KEY, bm.company(s), imp, {ren}, actor=OWNER, now=NOW, today=TODAY)
        s.commit()
        body = next(r.body for r in service.active(s, ["goal"]) if r.key == "fy27_net_revenue")
    assert body["name"] == "₹60 Cr net revenue in FY27, by 31 Mar"
    assert body["target"] == "600000000"
