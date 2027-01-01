# SPDX-License-Identifier: Apache-2.0
"""A scope's `only` (Members 2.0, 0.49): "only these values of a breakdown", next to `exclude`, and
the person switches; `in_view`, the one check every page, partial and tool asks for a member."""

from __future__ import annotations

from types import SimpleNamespace

from othor.briefs import rules, scope

SPEC = {
    "metrics": {
        "net_revenue": {"area": "Sales", "breakdowns": ["region", "customer"], "components": []},
        "orders": {"area": "Sales", "breakdowns": ["region"]},
        "cash_balance": {"area": "Finance", "breakdowns": []},
        "dso": {"area": "Collections", "breakdowns": ["customer"], "components": ["net_revenue"]},
        "metres_dispatched": {"area": "Operations", "breakdowns": ["plant"]},
    }
}
NORTH = {"areas": ["Sales"], "metrics": None, "only": {"region": ["North"]}, "exclude": {}}


def f(metric: str, b: str | None = None, v: str | None = None, *ents: str) -> dict[str, object]:
    return {"metric": metric, "breakdown": b, "breakdown_value": v, "entities": list(ents)}


def test_only_keeps_its_values_and_drops_the_rest() -> None:
    assert scope.finding_in(SPEC, NORTH, f("net_revenue", "region", "North", "North"))
    assert not scope.finding_in(SPEC, NORTH, f("net_revenue", "region", "South", "South"))
    assert not scope.finding_in(SPEC, NORTH, f("orders", "region", "East", "East"))


def test_a_company_total_needs_the_company_totals_switch() -> None:
    total = f("net_revenue")
    assert not scope.finding_in(SPEC, NORTH, total)
    assert scope.finding_in(SPEC, {**NORTH, "company_totals": True}, total)


def test_a_breakdown_only_cant_place_is_left_out() -> None:
    """A customer's finding can't be placed in a zone from the finding alone: left out (safe)."""
    assert not scope.finding_in(SPEC, NORTH, f("net_revenue", "customer", "Aravika", "Aravika"))
    # ...even with company totals on: a customer is not a company total
    on = {**NORTH, "company_totals": True}
    assert not scope.finding_in(SPEC, on, f("net_revenue", "customer", "Aravika", "Aravika"))


def test_a_number_that_doesnt_split_is_whole_company() -> None:
    finance = {"areas": ["Finance"], "metrics": None, "only": {"region": ["North"]}}
    assert scope.finding_in(SPEC, finance, f("cash_balance"))


def test_areas_still_apply_with_only() -> None:
    assert not scope.finding_in(SPEC, NORTH, f("metres_dispatched", "plant", "Surat", "Surat"))


def test_without_only_nothing_changes() -> None:
    old = {"metrics": None, "areas": ["Sales"], "exclude": {"region": ["Export"]}}
    assert scope.finding_in(SPEC, old, f("net_revenue"))
    assert scope.finding_in(SPEC, old, f("net_revenue", "customer", "X", "X"))
    assert not scope.finding_in(SPEC, old, f("net_revenue", "region", "Export", "Export"))


def test_value_in() -> None:
    assert scope.value_in(NORTH, "region", "North")
    assert not scope.value_in(NORTH, "region", "South")
    assert scope.value_in(NORTH, "segment", "Retail") is False  # can't be placed
    assert scope.value_in({"only": {}}, "region", "South")


def test_shared_numbers_switch_walks_components() -> None:
    col = {"areas": ["Sales"], "metrics": None, "only": {}, "shared_numbers": True}
    assert scope.metric_in(SPEC, col, "dso")  # computed from net revenue
    assert not scope.metric_in(SPEC, {**col, "shared_numbers": False}, "dso")


def test_brief_fits_inside() -> None:
    mine = {"areas": ["Sales"], "metrics": None, "only": {"region": ["North"]}}
    assert scope.fits_inside(mine, NORTH)
    assert not scope.fits_inside({"areas": ["Sales"], "metrics": None}, NORTH)  # every zone
    assert not scope.fits_inside({"areas": ["Sales"], "only": {"region": ["South"]}}, NORTH)
    assert not scope.fits_inside({"areas": None, "only": {"region": ["North"]}}, NORTH)
    assert not scope.fits_inside({"areas": ["Finance"], "only": {"region": ["North"]}}, NORTH)
    assert scope.fits_inside({"areas": ["Sales"]}, {"areas": ["Sales", "Finance"], "only": {}})


def test_in_view_for_admins_is_everything() -> None:
    admin = SimpleNamespace(role="admin", scope=None)
    assert scope.in_view(admin, "finding", f("net_revenue", "region", "South"), SPEC)
    assert scope.in_view(None, "finding", f("net_revenue", "region", "South"), SPEC)


def test_in_view_for_a_member() -> None:
    m = SimpleNamespace(role="member", scope=NORTH)
    assert scope.in_view(m, "finding", f("net_revenue", "region", "North", "North"), SPEC)
    assert not scope.in_view(m, "finding", f("net_revenue", "region", "South", "South"), SPEC)
    assert scope.in_view(m, "metric", "orders", SPEC)
    assert not scope.in_view(m, "metric", "cash_balance", SPEC)
    assert scope.in_view(m, "value", ("region", "North"), SPEC)
    assert not scope.in_view(m, "value", ("region", "West"), SPEC)
    assert scope.in_view(m, "brief", {"areas": ["Sales"], "only": {"region": ["North"]}}, SPEC)
    assert not scope.in_view(m, "brief", {"areas": None}, SPEC)


def test_a_member_without_a_scope_sees_nothing() -> None:
    """Fail closed: a member row with no scope stored is never read as "everything"."""
    m = SimpleNamespace(role="member", scope=None)
    assert not scope.in_view(m, "finding", f("net_revenue", "region", "North", "North"), SPEC)
    assert not scope.in_view(m, "metric", "orders", SPEC)


def test_watch_with_a_breakdown_value() -> None:
    w = {"indicator": {"metric": "orders", "breakdown": "region", "breakdown_value": "South"}}
    assert not scope.watch_in(SPEC, NORTH, w)
    w2 = {"indicator": {"metric": "orders", "breakdown": "region", "breakdown_value": "North"}}
    assert scope.watch_in(SPEC, NORTH, w2)
    w3 = {"indicator": {"metric": "orders"}}  # a company total
    assert not scope.watch_in(SPEC, NORTH, w3)


def test_a_whole_company_figure() -> None:
    m = SimpleNamespace(role="member", scope=NORTH)
    assert not scope.in_view(m, "total", "net_revenue", SPEC)
    on = SimpleNamespace(role="member", scope={**NORTH, "company_totals": True})
    assert scope.in_view(on, "total", "net_revenue", SPEC)


def test_nothing_survives_a_copy() -> None:
    sc = dict(scope.NOTHING)
    assert not scope.finding_in(SPEC, sc, f("net_revenue", "region", "North", "North"))
    assert not scope.metric_in(SPEC, sc, "orders")
    assert not scope.in_view(sc, "finding", f("orders"), SPEC)
    assert not scope.fits_inside({"areas": ["Sales"]}, sc)


def test_a_number_pinned_to_another_region_is_out():
    """Export share reads Export's rows only: a North member doesn't see it, though it doesn't
    split by region; a number that merely splits by region (its breakdown query names every
    value) stays."""
    from othor.briefs.scope import in_view, metric_in

    spec = {
        "metrics": {
            "export_invoiced": {
                "area": "Sales",
                "queries": {"month:": "SELECT … WHERE customers.region = 'Export'"},
            },
            "invoiced": {
                "area": "Sales",
                "breakdowns": ["region"],
                "queries": {
                    "month:": "SELECT sum(x) FROM invoices",
                    "month:region": "CASE WHEN r = 'Export' THEN 'Export' END",
                },
            },
            "export_share": {"area": "Sales", "components": ["export_invoiced", "invoiced"]},
            "cash": {"area": "Sales", "name": "Cash", "breakdowns": []},
        }
    }
    sc = {
        "areas": ["Sales"],
        "only": {"region": ["North"]},
        "others": {"region": ["South", "Export"]},
    }
    assert not metric_in(spec, sc, "export_share")
    assert not in_view(sc, "total", "export_share", spec)
    assert metric_in(spec, sc, "invoiced")
    assert metric_in(spec, sc, "cash") and in_view(sc, "total", "cash", spec)
    assert metric_in(spec, {**sc, "others": {}}, "export_share")  # nothing to tell it by


def test_shared_numbers_off_keeps_out_a_brief_that_shows_one() -> None:
    """A brief on Sales shows a number of Finance's worked out from Sales; someone whose switch for
    shared numbers is off doesn't open it. A brief that has none of them stays theirs."""
    spec = {
        "metrics": {
            "revenue": {"area": "Sales"},
            "margin": {"area": "Finance", "components": ["revenue"]},
        }
    }
    off = {"areas": ["Sales"], "metrics": None, "only": {}, "shared_numbers": False}
    assert not scope.fits_inside({"areas": ["Sales"]}, off, spec)
    assert not scope.fits_inside({"areas": ["Sales"]}, off)  # nothing to tell it from: left out
    assert scope.fits_inside({"areas": ["Sales"], "shared_numbers": False}, off, spec)
    assert scope.fits_inside({"areas": ["Sales"]}, {**off, "shared_numbers": True}, spec)
    alone = {"metrics": {"revenue": {"area": "Sales"}, "cash": {"area": "Finance"}}}
    assert scope.fits_inside({"areas": ["Sales"]}, off, alone)


def test_a_person_with_single_numbers_only_never_gets_the_whole_company() -> None:
    """Coverage saved with no area ticked and one number added: that number, nothing else."""
    spec = {"metrics": {"revenue": {"area": "Sales"}, "cash": {"area": "Finance"}}}
    part = {
        "areas": [],
        "metrics": None,
        "only": {},
        "adds": [{"metric": "cash", "label": "Cash balance"}],
        "company_totals": False,
        "shared_numbers": True,
        "can_suggest": True,
    }
    assert scope.in_view(part, "total", "cash", spec)
    for kind in ("metric", "total"):
        assert not scope.in_view(part, kind, "revenue", spec)
    assert not scope.in_view(part, "finding", {"metric": "revenue"}, spec)
    assert not scope.in_view(part, "brief", {"areas": ["Finance"]}, spec)
    assert not scope.in_view(part, "brief", {}, spec)
    assert scope.covers_line(part) == "Cash balance"
    assert scope.areas_of({"areas": []}) is None  # a brief's empty list is still every area


# --- 0.61.19 (a private report, 28 Dec 2026) ------------------------------------------------------

SALES = {"areas": ["Sales"], "metrics": None, "only": {}, "exclude": {}, "company_totals": True}
PAIR = {
    **f("net_revenue", "", None, "cash_balance", "net_revenue"),
    "detector": "broken_relationship",
    "series": ["net_revenue|week||", "cash_balance|week||"],
}
ACROSS = {**f("net_revenue", "region", None, "South", "East"), "detector": "concentration"}


def test_a_finding_on_two_numbers_needs_both() -> None:
    assert scope.numbers_of(SPEC, PAIR) == ["net_revenue", "cash_balance"]
    assert not scope.finding_in(SPEC, SALES, PAIR)
    assert scope.finding_in(SPEC, {**SALES, "areas": ["Sales", "Finance"]}, PAIR)
    # by its series alone, or its entities alone
    assert not scope.finding_in(SPEC, SALES, {**PAIR, "entities": []})
    assert not scope.finding_in(SPEC, SALES, {**PAIR, "series": []})
    # the first number given on its own doesn't bring the second with it
    own = {"areas": [], "only": {}, "adds": [{"metric": "net_revenue"}], "company_totals": False}
    assert scope.finding_in(SPEC, own, f("net_revenue"))
    assert not scope.finding_in(SPEC, own, PAIR)


def test_a_finding_across_several_places_is_not_a_company_total() -> None:
    on = {**NORTH, "company_totals": True}
    assert scope.finding_in(SPEC, on, f("net_revenue"))  # a real total
    assert not scope.finding_in(SPEC, on, ACROSS)
    assert not scope.finding_in(SPEC, on, {**ACROSS, "breakdown": "customer"})
    assert scope.finding_in(SPEC, SALES, ACROSS)  # every place is theirs
    # a missing record is about the entity it names
    gone = {**f("orders", "region", None, "North"), "detector": "missing_records"}
    assert scope.finding_in(SPEC, on, gone)
    assert not scope.finding_in(SPEC, on, {**gone, "entities": ["South"]})


def test_an_added_number_at_one_place_never_shows_the_others() -> None:
    add = {"metric": "net_revenue", "only": {"region": ["North"]}}
    own = {"areas": [], "only": {}, "adds": [add], "company_totals": True}
    assert scope.finding_in(SPEC, own, f("net_revenue", "region", "North", "North"))
    assert not scope.finding_in(SPEC, own, ACROSS)


def test_a_brief_made_by_the_old_rules_keeps_its_findings() -> None:
    """Replay: an issue sealed with rules 19 is made as it was; a person's part never is."""
    brief = {"areas": ["Sales"], "metrics": None, "exclude": {}}
    assert not scope.finding_in(SPEC, brief, PAIR)
    with rules.brief_rules("19"):
        assert scope.finding_in(SPEC, brief, PAIR)
        assert not scope.finding_in(SPEC, SALES, PAIR)
