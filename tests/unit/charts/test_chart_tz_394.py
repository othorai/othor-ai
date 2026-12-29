# SPDX-License-Identifier: Apache-2.0
"""#394 (Sunny Oak, America/Chicago): stored chart settings said Asia/Kolkata. A new chart takes
the company's zone (set around a night and its replay from the run's spec, or a web request's
display zone); a run made with brief rules 16 or before replays with India's, as made."""

from __future__ import annotations

from othor.briefs import rules
from othor.charts.spec import Period, chart_tz
from othor.core import fmt


def test_a_chart_takes_the_companys_zone():
    with chart_tz("America/Chicago"):
        assert Period("week").tz == "America/Chicago"


def test_a_web_request_uses_its_display_zone():
    with fmt.display_tz("America/New_York"):
        assert Period("week").tz == "America/New_York"


def test_an_indian_company_and_no_zone_stay_india():
    assert Period("week").tz == "Asia/Kolkata"
    with chart_tz("Asia/Kolkata"):
        assert Period("week").tz == "Asia/Kolkata"


def test_a_run_made_with_rules_16_replays_with_india():
    with rules.brief_rules("16"), chart_tz("America/Chicago"):
        assert Period("week").tz == "Asia/Kolkata"


def test_a_stored_period_keeps_its_zone():
    with chart_tz("America/Chicago"):
        assert Period(**{"grain": "week", "tz": "Asia/Kolkata"}).tz == "Asia/Kolkata"
