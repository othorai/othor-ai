# SPDX-License-Identifier: Apache-2.0
"""#207 (a tester's company, 30 Nov 2026): the brief editor saved `areas: []` for a company whose
Business Model has no areas, and the brief then left out every watch above its limit (and every
goal and item). From rules 8 an empty list keeps the whole company; the editor saves None."""

from __future__ import annotations

from othor.briefs import rules, scope
from othor.briefs.edit import apply_form

SPEC = {"metrics": {"total_expenses": {"name": "Total expenses", "status": "active"}}}
WATCH = {"status": "breached", "indicator": {"kind": "value", "metric": "total_expenses"}}


def test_an_empty_area_list_keeps_the_whole_company() -> None:
    sc = {"metrics": None, "exclude": {}, "areas": []}
    with rules.brief_rules("8"):
        assert scope.watch_in(SPEC, sc, WATCH)
        assert scope.metric_in(SPEC, sc, None)  # a company-wide count stays too
    with rules.brief_rules("7"):  # a run made before replays as it was
        assert not scope.watch_in(SPEC, sc, WATCH)


def test_the_editor_saves_no_areas_as_the_whole_company() -> None:
    draft = {"scope": {"metrics": None, "exclude": {}}}
    got = apply_form("numbers", {"areas_shown": "1", "areas_all": [], "areas": []}, draft)
    assert got["scope"]["areas"] is None
    some = apply_form(
        "numbers", {"areas_shown": "1", "areas_all": ["Sales", "Costs"], "areas": ["Sales"]}, draft
    )
    assert some["scope"]["areas"] == ["Sales"]
