# SPDX-License-Identifier: Apache-2.0
"""Companies kept apart, files checked on the server (U1; docs/security.md §4b): another
company's document id is never matched (its document reads as one of your own) and its import is
not found; a wrong kind, a scanned PDF, a file over 5 MB and a zip bomb are refused before
anything is read; nothing of the document is logged."""

from __future__ import annotations

import io
import logging
import zipfile

import pytest

from othor.bm_document import flow
from othor.core.tenancy import tenant_scope
from tests.unit.bm_document.helpers import export, ref_of, set_field, upload


def test_another_companys_document_is_never_matched(bm, settings, two_companies):
    _a, other = two_companies
    doc, data = export(bm, settings, "md")
    md = set_field(data.decode(), ref_of(doc, "goal", "dso_under_45"), "Target", "at most 40 days")
    theirs = upload(bm, settings, "e.md", md.encode(), cid=other)
    assert theirs.export_id is None and theirs.doc_id is None
    assert theirs.rows["notes"]["own"] is True  # read as a document of their own
    with bm.sf() as s, tenant_scope(bm.cid):
        assert flow.get(s, str(theirs.id)) is None  # another company's import: not found
    with bm.sf() as s, tenant_scope(other):
        assert flow.get(s, str(theirs.id)) is not None


def _refused(bm, settings, name, data):
    with pytest.raises(flow.Refused) as e:
        upload(bm, settings, name, data)
    return e.value.code


def test_files_are_checked_before_reading(bm, settings, caplog):
    assert _refused(bm, settings, "targets.numbers", b"x") == "kind"
    assert _refused(bm, settings, "targets.xlsx", b"x") == "kind"  # not read here
    assert _refused(bm, settings, "big.md", b"a" * (5 * 1024 * 1024 + 1)) == "too_big"
    assert _refused(bm, settings, "fake.docx", b"not a zip") == "mismatch"
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "x")
        z.writestr("word/document.xml", b"\0" * (210 * 1024 * 1024))
    assert _refused(bm, settings, "bomb.docx", bomb.getvalue()) == "too_big"
    assert _refused(bm, settings, "latin.md", "café".encode("latin-1")) == "mismatch"
    scan = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    caplog.set_level(logging.DEBUG)
    assert _refused(bm, settings, "scan.pdf", scan) == "scan"
    secret = "Rebates are booked in 4410 from November"
    doc, data = export(bm, settings, "md")
    md = set_field(data.decode(), ref_of(doc, "rule", "freight_metres"), "Rule", secret)
    upload(bm, settings, "e.md", md.encode())
    assert secret not in caplog.text
