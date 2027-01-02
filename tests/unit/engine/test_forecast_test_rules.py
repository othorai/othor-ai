# SPDX-License-Identifier: Apache-2.0
"""#560: a customer's two-month pause is a known pattern over most of the last 12 weeks. Every
weekly number lost its forecast, and the page said "needs 1 more week of history" each week."""

from __future__ import annotations

from othor.engine.forecast.select import BACKTEST, sealed_test_rules, select

N = 60
V = [100.0 + 5 * i + (0.3 if i % 2 else -0.3) for i in range(N)]


def _mask(*weeks: int) -> list[bool]:
    return [i in weeks for i in range(N)]


def test_weeks_before_a_long_known_pattern_test_the_method():
    paused = _mask(*range(N - 12, N - 3))  # nine of the last twelve
    assert select(V, "week", paused, rules=1) is None
    got = select(V, "week", paused)
    assert got is not None and len(got.origins) == BACKTEST
    assert not any(paused[i] for i in got.origins)
    assert got.origins[-3:] == (N - 3, N - 2, N - 1)  # the newest ordinary weeks are kept


def test_a_short_pattern_changes_nothing():
    for mask in (_mask(), _mask(N - 5), _mask(*range(N - 12, N - 4))):
        assert select(V, "week", mask) == select(V, "week", mask, rules=1) is not None


def test_a_young_number_still_has_nothing_to_say():
    assert select(V[:9], "week", _mask()[:9]) is None


def test_a_night_that_names_no_test_rules_ran_the_first():
    assert sealed_test_rules(None) == sealed_test_rules({}) == 1
    assert sealed_test_rules({"test_rules": 2}) == 2
