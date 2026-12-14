# SPDX-License-Identifier: Apache-2.0
"""Shared steps: export, edit the exported text, upload it back."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from othor.bm_document import flow, write
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from tests.unit.bm_document.conftest import TODAY
from tests.unit.ontology.conftest import OWNER

NOW = dt.datetime(2026, 11, 27, 9, 0, tzinfo=dt.UTC)
KEY = InstanceKey(b"k" * 32)


def export(bm: Any, settings: Any, f: str = "md") -> tuple[Any, bytes]:
    with bm.sf() as s, tenant_scope(bm.cid):
        got = write.export(s, settings, bm.company(s), f, actor=OWNER, today=TODAY)
        s.commit()
    return got


def upload(bm: Any, settings: Any, name: str, data: bytes, gateway: Any = None, cid: Any = None):
    with bm.sf() as s, tenant_scope(cid or bm.cid):
        from othor.core.models import Company

        company = s.get(Company, cid or bm.cid)
        imp = flow.upload(
            s,
            settings,
            KEY,
            company,
            filename=name,
            data=data,
            actor=OWNER,
            now=NOW,
            today=TODAY,
            gateway=gateway,
        )
        s.commit()
        return imp


def entry_of(md: str, ref: str) -> str:
    m = re.search(rf"^### {ref} · .*?(?=^### |^## |\Z)", md, re.S | re.M)
    assert m, ref
    return m.group(0)


def set_field(md: str, ref: str, label: str, value: str) -> str:
    block = entry_of(md, ref)
    new, n = re.subn(rf"^- {re.escape(label)}:.*$", f"- {label}: {value}", block, flags=re.M)
    assert n == 1, (ref, label)
    return md.replace(block, new)


def drop_entry(md: str, ref: str) -> str:
    return md.replace(entry_of(md, ref), "")


def ref_of(doc: Any, type_: str, key: str) -> str:
    return next(e.ref for e in doc.entries() if (e.type, e.key) == (type_, key))


def rows(imp: Any) -> list[dict[str, Any]]:
    return list(imp.rows.get("rows") or [])
