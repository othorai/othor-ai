# SPDX-License-Identifier: Apache-2.0
"""Members 2.0 follow-up (0.49.1): the Business Model a member reads marks a number none of their
places limits as "Whole company", beside the split chips of the numbers their places do limit."""

from __future__ import annotations

from othor.web.member import numbers

SPEC = {
    "breakdowns": {"region": {"name": "region"}},
    "metrics": {
        "sales": {"name": "Sales", "area": "Sales", "breakdowns": ["region"]},
        "dso": {"name": "DSO", "area": "Sales", "breakdowns": []},
    },
}
NORTH = {"areas": ["Sales"], "only": {"region": ["North"]}}


def test_a_number_not_limited_to_their_places_reads_whole_company() -> None:
    rows = {r["name"]: r for r in numbers(SPEC, NORTH)}
    assert rows["Sales"]["splits"] == ["Region · North only"]
    assert rows["DSO"]["splits"] == ["Whole company"]


def test_a_member_with_no_places_sees_whole_company_on_every_number() -> None:
    rows = numbers(SPEC, {"areas": ["Sales"]})
    assert rows and all(r["splits"] == ["Whole company"] for r in rows)
