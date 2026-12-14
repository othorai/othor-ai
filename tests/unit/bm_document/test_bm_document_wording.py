# SPDX-License-Identifier: Apache-2.0
"""The Business Model document's wording (fixes 0.42.1, read by an insurance pilot's owner):
every thing an owner owns by its plain name, never a stored key; the floor's Why explains the
amount actually used."""

from __future__ import annotations

import re

from othor.bm_document import build as b
from othor.core.tenancy import tenant_scope
from othor.ontology import service
from tests.unit.bm_document.conftest import TODAY
from tests.unit.bm_document.helpers import export, ref_of, rows, set_field, upload
from tests.unit.ontology.conftest import OWNER


def _doc(bm, settings):
    with bm.sf() as s, tenant_scope(bm.cid):
        d = b.build(s, settings, bm.company(s), TODAY)
        s.commit()
    return d


def _fields(d, type_, key):
    e = next(e for e in d.entries() if (e.type, e.key) == (type_, key))
    return {f.label: f.value for f in e.fields}


def test_owners_own_things_by_their_plain_names(bm, settings):
    d = _doc(bm, settings)
    refs = {(e.type, e.key): e.ref for e in d.entries()}
    priya = _fields(d, "owner", "priya")["Owns"]
    # a breakdown by its name, a check by its plain name, a rule by its kind and entry number
    assert priya.split(", ") == [
        "Orders",
        "Order book",
        "Customer",
        "Missing records",
        "Average order value",
        f"A cross-check ({refs[('rule', 'dispatch_invoice')]})",
    ]
    for o in ("priya", "lena", "arjun"):
        assert not re.search(r"\b[a-z]+_[a-z_]+\b", _fields(d, "owner", o)["Owns"]), o
    assert _fields(d, "owner", "arjun")["Owns"] == "Dispatch time, Coimbatore"


def test_an_unknown_key_reads_as_words(bm, settings):
    with bm.sf() as s, tenant_scope(bm.cid):
        o = next(r for r in service.active(s, ["owner"]) if r.key == "arjun")
        body = {**o.body, "areas": [*o.body["areas"], "issued_vs_collected"]}
        service.apply(s, [service.put("owner", "arjun", body)], actor=OWNER, reason="t")
        s.commit()
    owns = _fields(_doc(bm, settings), "owner", "arjun")["Owns"]
    assert owns == "Dispatch time, Coimbatore, Issued vs collected"


def test_plain_names_read_back_to_their_keys(bm, settings):
    """The owner edits an Owns line written in plain names: each name finds its key again."""
    doc, data = export(bm, settings, "md")
    o = ref_of(doc, "owner", "priya")
    rule = ref_of(doc, "rule", "dispatch_invoice")
    md = set_field(
        data.decode(), o, "Owns", f"Orders, Customer, Missing records, A cross-check ({rule})"
    )
    imp = upload(bm, settings, "edited.md", md.encode())
    (r,) = [x for x in rows(imp) if x["ref"] == o]
    assert r["act"]["changes"][0]["body"]["areas"] == [
        "orders",
        "customer",
        "missing_records",
        "dispatch_invoice",
    ]


def test_the_floor_says_why_this_amount(bm, settings):
    """The default floor: Why says it's the starting amount; never a suggestion read as the
    reason for a different amount."""
    f = _fields(_doc(bm, settings), "materiality", "company")
    assert f["Over"].endswith(" at stake")
    assert f["Why"].startswith("The amount every company starts with")
