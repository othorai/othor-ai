# SPDX-License-Identifier: Apache-2.0
"""New brief's "Ask" row names what its owner owns in plain names (fixes 0.42.1), never the
Business Model's stored keys ("partner_bank", "issued_vs_collected")."""

from __future__ import annotations

from othor.web.brief_view import _owner_note

SPEC = {
    "metrics": {"collections_amount": {"name": "Premium collected"}},
    "breakdowns": {"partner_bank": {"name": "Partner bank"}},
    "rules": [
        {"key": "issued_vs_collected", "kind": "reconcile", "text": "Every policy is collected"}
    ],
}


def test_owned_things_by_their_plain_names():
    o = {
        "name": "Head of Operations",
        "role": "Operations",
        "areas": [
            "collections_amount",
            "partner_bank",
            "issued_vs_collected",
            "missing_records",
            "Coimbatore",
            "product_category",
        ],
    }
    assert _owner_note(o, SPEC) == (
        "Operations, owns Premium collected, Partner bank, Every policy is collected, "
        "Missing records, Coimbatore, Product category"
    )
    assert _owner_note(None, SPEC) == ""
