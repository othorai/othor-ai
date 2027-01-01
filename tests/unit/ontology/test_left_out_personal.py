# SPDX-License-Identifier: Apache-2.0
"""A column can become personal after its number was confirmed (#425: migration 0062 marks
`net_pay`). The column is never read again, and only what reads it stops, never the night."""

from __future__ import annotations

import copy

import pytest
import sqlalchemy as sa

from othor.connectors.models import SourceColumn, SourceTable
from othor.connectors.sql.query_log import guard_sql, personal_map
from othor.core.tenancy import tenant_scope
from othor.ontology import service
from othor.ontology.compiler import PersonalColumnRejected, compile_version
from othor.ontology.compiler import api as capi
from othor.ontology.compiler.catalog import load_catalog
from othor.ontology.models import Spec
from tests.unit.ontology.conftest import OWNER


def _mark(s, table: str, column: str, personal: bool = True) -> None:
    t = s.scalars(sa.select(SourceTable).where(SourceTable.name == table)).first()
    c = s.scalars(
        sa.select(SourceColumn).where(SourceColumn.table_id == t.id, SourceColumn.name == column)
    ).one()
    c.is_personal = personal
    s.flush()


def _active(doc) -> set[str]:
    return {k for k, m in doc["metrics"].items() if m.get("status") == "active"}


def _reads_nothing_personal(s, doc) -> None:
    personal = personal_map(load_catalog(s).tables.values())
    for sql in capi._sql_in({"m": doc["metrics"], "p": doc["probes"]}):
        guard_sql(sql, personal)


def _night(s, world, version=None):
    return compile_version(s, world.company(s), version, night=True)


def test_only_the_number_on_the_column_stops(world):
    with world.sf() as s, tenant_scope(world.cid):
        first = compile_version(s, world.company(s))
        assert _night(s, world).id == first.id  # nothing became personal: the same spec
        _mark(s, "bank_ledger", "balance")
        spec = _night(s, world)
        assert spec.id != first.id and s.get(Spec, first.id).compiled == first.compiled
        doc = spec.compiled
        _reads_nothing_personal(s, doc)
        gone = _active(first.compiled) - _active(doc)
        m = doc["metrics"]["cash_balance"]
        assert "cash_balance" in gone and "queries" not in m
        # what else stops is only what is worked out from it
        for k in gone - {"cash_balance"}:
            assert "cash_balance" in first.compiled["metrics"][k]["components"]
        assert m["status"] == "needs_source" and m["unread"]["use"] == "personal"
        assert m["needs"].endswith("bank_ledger that is now marked personal")
        assert "balance" not in m["needs"].replace("bank_ledger", "")  # the column isn't named
        assert doc["left_out"] == ["cash_balance"]
        for k in _active(doc):  # every other number is exactly as it was
            assert doc["metrics"][k] == first.compiled["metrics"][k]
        # the next night reuses it, and so does a page
        assert _night(s, world).id == spec.id
        assert compile_version(s, world.company(s)).id == spec.id


def test_it_comes_back_when_the_column_is_no_longer_personal(world):
    with world.sf() as s, tenant_scope(world.cid):
        first = compile_version(s, world.company(s))
        _mark(s, "bank_ledger", "balance")
        less = _night(s, world)
        _mark(s, "bank_ledger", "balance", False)
        back = _night(s, world)
        assert back.id != less.id and back.hash == first.hash
        assert compile_version(s, world.company(s)).id == back.id


def test_a_new_compiler_leaves_it_out_too(world):
    """The second way it failed: no stored spec for this compiler."""
    with world.sf() as s, tenant_scope(world.cid):
        _mark(s, "bank_ledger", "balance")
        doc = _night(s, world).compiled
        assert doc["left_out"] == ["cash_balance"] and len(_active(doc)) > 5


def test_a_personal_breakdown_goes_and_the_number_stays(world):
    with world.sf() as s, tenant_scope(world.cid):
        first = compile_version(s, world.company(s)).compiled
        assert first["metrics"]["line_revenue"]["breakdowns"]
        _mark(s, "items", "family")
        doc = _night(s, world).compiled
        m = doc["metrics"]["line_revenue"]
        assert m["status"] == "active" and "family" in "".join(m["unread_breakdowns"])
        assert not set(m["unread_breakdowns"]) & set(m["breakdowns"])
        _reads_nothing_personal(s, doc)


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("approvals", "discount_amount"),
        ("customers", "name"),
        ("customers", "gstin"),
        ("fact_order", "order_no"),
        ("dim_customer", "customer_name"),
    ],
)
def test_the_checks_beside_the_numbers_never_stop_the_night(world, table, column):
    with world.sf() as s, tenant_scope(world.cid):
        first = compile_version(s, world.company(s)).compiled
        _mark(s, table, column)
        doc = _night(s, world).compiled
        assert doc["left_out"]
        _reads_nothing_personal(s, doc)
        assert len(_active(doc)) >= len(_active(first)) - 4


def test_another_change_still_goes_through_and_a_new_personal_one_is_refused(world):
    with world.sf() as s, tenant_scope(world.cid):
        compile_version(s, world.company(s))
        _mark(s, "bank_ledger", "balance")
        live = {r.key: copy.deepcopy(r.body) for r in service.active(s, ["metric"])}
        orders = {**live["orders"], "description": "Orders taken."}
        service.apply(s, [service.put("metric", "orders", orders)], actor=OWNER, reason="t")
        doc = compile_version(s, world.company(s)).compiled  # an edit, not a night
        assert doc["left_out"] == ["cash_balance"]
        # the same column in a new number: refused, as ever
        new = {**live["cash_balance"], "name": "Cash again"}
        service.apply(s, [service.put("metric", "cash_again", new)], actor=OWNER, reason="t")
        with pytest.raises(PersonalColumnRejected) as e:
            compile_version(s, world.company(s))
        assert e.value.metric in ("cash_again", "cash_balance")
        assert _night(s, world).compiled["left_out"] == ["cash_again", "cash_balance"]


def test_trying_out_a_change_uses_the_same_rule(world):
    with world.sf() as s, tenant_scope(world.cid):
        compile_version(s, world.company(s))
        _mark(s, "bank_ledger", "balance")
        recs = {(r.type, r.key): r.body for r in service.active(s)}
        assert capi.compile_change(s, world.company(s), recs)["left_out"] == ["cash_balance"]
        recs[("metric", "cash_again")] = {**recs[("metric", "cash_balance")], "name": "Cash again"}
        with pytest.raises(PersonalColumnRejected):
            capi.compile_change(s, world.company(s), recs)
