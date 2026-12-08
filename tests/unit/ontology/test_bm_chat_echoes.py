# SPDX-License-Identifier: Apache-2.0
"""#236 (1 Dec 2026, indigodemo, 0.43.3): "Net revenue is invoiced value minus rebates (erp_db
cost_ledger account 4410)" in Update your Business Model was answered "I couldn't turn that into
a change I can check". The model's draft (read from the model call log, below with the sample's
source name) was sound, but it wrote unchanged fields back as the prompt asks (grain, status, the
filter's 4410 as text), and the field check held them against the fields a change may touch.

The world is the full sample Business Model, where Rebates already exists; the model is a fake
returning the draft Claude returned on prod."""

from __future__ import annotations

import json
from typing import Any

import pytest

from othor.core.tenancy import tenant_scope
from othor.home import changes as hc
from othor.ontology import service
from tests.fixtures.sample_company.catalog import catalog_from_generator
from tests.fixtures.sample_company.ontology import m, op, sample_ontology
from tests.unit.ontology.conftest import OWNER, World
from tests.unit.ontology.test_level_paths import _ch, _draft

LINE = '"Net revenue is invoiced value minus rebates (erp_db cost_ledger account 4410)'
LEDGER = {"source": "erp_db", "schema": "erp_db", "table": "cost_ledger"}
SPLITS = ["region", "segment", "customer", "plant"]
# the 1 Dec draft, as returned
PROD = [
    _ch(
        "metric",
        "rebates",
        {
            "breakdowns": SPLITS,
            "description": "Rebates booked to account 4410 in cost_ledger",
            "grain": "month",
            "name": "Rebates",
            "status": "active",
            "table": LEDGER,
            "measure": {"agg": "sum", "expr": {"col": "amount"}},
            "date": "entry_date",
            "filters": [{"op": "=", "args": [{"col": "account_code"}, {"lit": "4410"}]}],
        },
    ),
    _ch(
        "metric",
        "net_revenue",
        {
            "area": "Sales",
            "breakdowns": SPLITS,
            "description": "Invoiced value minus rebates (account 4410 in cost_ledger)",
            "grain": "month",
            "name": "Net revenue",
            "status": "active",
            "formula": op("-", m("invoiced_value", "zero"), m("rebates", "zero")),
        },
    ),
]


@pytest.fixture
def full(session_factory, two_companies, sample) -> World:
    cid, _ = two_companies
    with session_factory() as s, tenant_scope(cid):
        catalog_from_generator(s, sample)
        service.apply(s, sample_ontology(), actor=OWNER, reason="Sample Business Model")
        service.confirm(s, actor=OWNER)
        s.commit()
    return World(session_factory, cid)


def _keys(items: list[dict[str, Any]]) -> list[str]:
    return [i["change"]["key"] for i in items if i.get("change")]


def test_the_1_dec_sentence_drafts_a_change(full: World) -> None:
    (text, items), gw = _draft(full, "ontology", LINE, PROD)
    assert text != hc.COULDNT, text
    assert "net_revenue" in _keys(items)
    nr = next(i for i in items if i["change"]["key"] == "net_revenue")
    # the change shown is the formula (credit notes leave it: the owner sees before → after)
    assert "credit_note_value" not in json.dumps(nr["change"]["body"]["formula"])
    assert nr["change"]["body"]["grain"] == "month"
    # the stray quote at the start is not what the model was given
    assert not gw.inputs["line"].startswith('"')


def test_restating_the_definition_as_it_is_says_so(full: World) -> None:
    """The draft writes back the Rebates part exactly (4410 as text) and nothing else."""
    rebates = json.loads(PROD[0]["body_json"])
    rebates.pop("description")
    (text, items), _ = _draft(full, "ontology", LINE, [_ch("metric", "rebates", rebates)])
    assert text != hc.COULDNT, text
    assert not _keys(items)


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("4410", 4410, True),
        ({"lit": "4410"}, {"lit": 4410}, True),
        ("4410", 4411, False),
        ("month", "month", True),
        (True, "True", False),
        (None, "None", False),
        ([1, 2], [1], False),
    ],
)
def test_same_value_written_two_ways(a: Any, b: Any, same: bool) -> None:
    assert hc._same(a, b) is same
