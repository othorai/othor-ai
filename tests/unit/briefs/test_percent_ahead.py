# SPDX-License-Identifier: Apache-2.0
"""0.45.1 (ABG demo, 3 Dec 2026): What's ahead read a percent stored as a fraction as
"First-pass QC: 0.9–1.0 expected", "1.0 expected"; it reads 92–100%, 96%."""

from decimal import Decimal

from othor.briefs import values


def test_a_percent_band_reads_in_percent() -> None:
    assert values.band("percent", Decimal("0.9213"), Decimal("1.0")) == "92.1–100%"


def test_a_percent_figure_reads_in_percent() -> None:
    assert values.rounded("percent", Decimal("0.964")) == "96.4%"
