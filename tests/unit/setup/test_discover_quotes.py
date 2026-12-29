# SPDX-License-Identifier: Apache-2.0
"""0.61.17: a table or column name with a quote mark in it stays one name in setup's queries."""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from othor.setup.discover import _q


def test_a_quote_mark_in_a_name_stays_in_the_name() -> None:
    for dialect, name in (("postgres", 'odd" name'), ("mysql", "odd` name")):
        sql = f"SELECT {_q(dialect, name)} FROM {_q(dialect, name)}"
        tree = sqlglot.parse_one(sql, read=dialect)
        assert [c.name for c in tree.find_all(exp.Column)] == [name]
        assert [t.name for t in tree.find_all(exp.Table)] == [name]


def test_ordinary_names_are_as_before() -> None:
    assert _q("postgres", "fact_invoice") == '"fact_invoice"'
    assert _q("mysql", "invoices") == "`invoices`"
