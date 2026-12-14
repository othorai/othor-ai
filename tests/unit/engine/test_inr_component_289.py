# SPDX-License-Identifier: Apache-2.0
"""#289 (0.48): a share's money is its ₹ numerator, in the formula's own order. The compiled
`components` are sorted by name, so a ₹ denominator that sorts first ("a_open" before
"b_over_60") was taken as the share's money; changepoint 8 reads the formula's order, a run made
with 7 or before keeps the old part (rule 2)."""

from __future__ import annotations

from typing import Any

from othor.engine.detectors import common
from othor.ontology.compiler.build import _derived_sql
from tests.fixtures.sample_company.ontology import m, op

KINDS = {"a_open": "snapshot", "b_over_60": "snapshot"}


class _Ctx:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec

    def metric(self, key: str) -> dict[str, Any]:
        return dict(self.spec["metrics"].get(key, {}))


def _spec(formula: dict[str, Any]) -> dict[str, Any]:
    q = {f"{g}:": _derived_sql("share", formula, g, None, KINDS) for g in ("day", "week")}
    return {
        "metrics": {
            "a_open": {"unit": "inr"},
            "b_over_60": {"unit": "inr"},
            "share": {"unit": "percent", "components": ["a_open", "b_over_60"], "queries": q},
        }
    }


def test_a_shares_money_is_its_numerator_even_when_its_denominator_sorts_first() -> None:
    ctx = _Ctx(_spec(op("/", m("b_over_60", "zero"), m("a_open"))))
    assert common.formula_order(ctx.metric("share")) == ["b_over_60", "a_open"]
    assert common.inr_component(ctx, "share") == "b_over_60"  # type: ignore[arg-type]
    # a run made with changepoint 7 or before replays with the part it took then
    assert common.inr_component(ctx, "share", in_formula_order=False) == "a_open"  # type: ignore[arg-type]


def test_the_numerator_first_in_name_order_is_unchanged() -> None:
    ctx = _Ctx(_spec(op("/", m("a_open"), m("b_over_60"))))
    assert common.inr_component(ctx, "share") == "a_open"  # type: ignore[arg-type]


def test_a_query_that_cant_be_read_keeps_the_compiled_order() -> None:
    spec = _spec(op("/", m("b_over_60"), m("a_open")))
    spec["metrics"]["share"]["queries"] = {"day:": "SELECT 1"}
    ctx = _Ctx(spec)
    assert common.formula_order(ctx.metric("share")) == []
    assert common.inr_component(ctx, "share") == "a_open"  # type: ignore[arg-type]
