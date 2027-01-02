# SPDX-License-Identifier: Apache-2.0
"""Regression tests for integer-only count-axis ticks."""

import pytest

from othor.charts.svg import _nice_ticks


@pytest.mark.parametrize("maximum", [3, 7, 12])
@pytest.mark.parametrize("most", [3, 4, 5])
def test_count_ticks_are_integers(maximum, most):
    ticks = _nice_ticks(0, maximum, most=most, integer=True)

    assert ticks
    assert len(ticks) <= most
    assert all(t == int(t) for t in ticks)


def test_count_ticks_avoid_fractional_steps():
    assert _nice_ticks(0, 10, most=3, integer=True) == [5]


def test_continuous_ticks_preserve_fractional_steps():
    assert _nice_ticks(0, 10, most=3) == [2.5, 5, 7.5]


def test_small_count_range_uses_whole_numbers():
    assert _nice_ticks(0, 3, most=5, integer=True) == [1, 2]
