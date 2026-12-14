# SPDX-License-Identifier: Apache-2.0
"""#307: the number panel's "Kind" fits a share in % and a ratio."""

from othor.web.sweep_view import kind_words


def test_a_share_is_neither_a_total_nor_a_value_as_of_a_day():
    assert kind_words({"kind": "flow", "unit": "inr"}) == "a total per period"
    assert kind_words({"kind": "stock", "unit": "inr"}) == "a value as of each day"
    assert kind_words({"kind": "flow", "unit": "percent"}) == "a share, per period"
    assert kind_words({"kind": "stock", "unit": "percent"}) == "a share as of each day"
    assert kind_words({"kind": "flow", "unit": "ratio"}) == "a ratio, per period"
