# SPDX-License-Identifier: Apache-2.0
"""A person's single numbers (Members 3.0, 0.50): `adds` takes in one number outside their areas,
whole or at one place ("Dispatch time at Coimbatore only"), and nothing else of that area. A
scope without `adds` answers as before, byte for byte."""

from __future__ import annotations

from othor.briefs import scope

SPEC = {
    "metrics": {
        "net_revenue": {"area": "Sales", "breakdowns": ["region", "plant"], "components": []},
        "orders": {"area": "Sales", "breakdowns": ["region"]},
        "dispatch_time": {"area": "Operations", "breakdowns": ["plant"]},
        "freight_per_metre": {"area": "Operations", "breakdowns": ["plant"]},
        "cash_balance": {"area": "Finance", "breakdowns": []},
    }
}
NORTH = {"areas": ["Sales"], "metrics": None, "only": {"region": ["North"]}, "exclude": {}}
AT = {
    "metric": "dispatch_time",
    "only": {"plant": ["Coimbatore"]},
    "label": "Dispatch time at Coimbatore",
}
PLUS = {**NORTH, "adds": [AT]}


def f(metric: str, b: str | None = None, v: str | None = None) -> dict[str, object]:
    return {"metric": metric, "breakdown": b, "breakdown_value": v, "entities": [v] if v else []}


def test_an_added_number_at_one_place() -> None:
    assert scope.finding_in(SPEC, PLUS, f("dispatch_time", "plant", "Coimbatore"))
    assert not scope.finding_in(SPEC, PLUS, f("dispatch_time", "plant", "Surat"))
    # its company total: not his (the place is Coimbatore only)
    assert not scope.finding_in(SPEC, PLUS, f("dispatch_time"))
    assert scope.in_view(PLUS, "metric", "dispatch_time", SPEC)
    assert not scope.in_view(PLUS, "total", "dispatch_time", SPEC)


def test_nothing_else_of_that_area() -> None:
    assert not scope.finding_in(SPEC, PLUS, f("freight_per_metre", "plant", "Coimbatore"))
    assert not scope.in_view(PLUS, "metric", "freight_per_metre", SPEC)


def test_his_own_part_is_unchanged() -> None:
    assert scope.finding_in(SPEC, PLUS, f("net_revenue", "region", "North"))
    assert not scope.finding_in(SPEC, PLUS, f("net_revenue", "region", "South"))
    # Coimbatore is a place for Dispatch time only, never for his other numbers
    assert not scope.finding_in(SPEC, PLUS, f("net_revenue", "plant", "Coimbatore"))


def test_a_whole_number_added() -> None:
    whole = {**NORTH, "adds": [{"metric": "cash_balance", "only": {}, "label": "Cash balance"}]}
    assert scope.finding_in(SPEC, whole, f("cash_balance"))
    assert scope.in_view(whole, "total", "cash_balance", SPEC)


def test_goal_and_watch_follow_the_same_rule() -> None:
    assert scope.goal_in(
        SPEC,
        PLUS,
        {"metric": "dispatch_time", "breakdown": "plant", "breakdown_value": "Coimbatore"},
    )
    assert not scope.goal_in(SPEC, PLUS, {"metric": "dispatch_time"})
    w = {"indicator": {"metric": "dispatch_time", "breakdown": "plant", "breakdown_value": "Surat"}}
    assert not scope.watch_in(SPEC, PLUS, w)


def test_without_adds_nothing_changes() -> None:
    for thing in (f("dispatch_time", "plant", "Coimbatore"), f("net_revenue", "region", "North")):
        assert scope.finding_in(SPEC, NORTH, thing) == scope.finding_in(
            SPEC, {**NORTH, "adds": []}, thing
        )
    assert not scope.finding_in(SPEC, NORTH, f("dispatch_time", "plant", "Coimbatore"))


def test_a_bad_add_fails_closed() -> None:
    bad = {**NORTH, "adds": [{"metric": "dispatch_time", "only": "Coimbatore"}]}
    assert not scope.finding_in(SPEC, bad, f("dispatch_time", "plant", "Surat"))
    assert scope.place_in(SPEC, PLUS, "dispatch_time", "plant", "Coimbatore")
    assert not scope.place_in(SPEC, PLUS, "dispatch_time", "plant", "Surat")


def test_covers_line_names_the_added_number() -> None:
    assert scope.covers_line(PLUS) == "Sales, North, and Dispatch time at Coimbatore"
    assert scope.covers_line(NORTH) == "Sales, North"
