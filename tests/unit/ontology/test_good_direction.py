# SPDX-License-Identifier: Apache-2.0
"""Good direction (Business Model 2.8, 0.40): the setting on each number, how code fills it from
the name, how it is versioned and compiled, and Othor AI's suggestions as To review drafts (never
applied on their own; a range's ends computed by code; a reason with a number replaced)."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal

import pytest
import sqlalchemy as sa

from othor.ai.gateway import ModelGateway, ProviderReply, TemplateProvider
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine import proposals
from othor.engine.store import Point
from othor.home import directions_ai
from othor.ontology import good_direction as gd
from othor.ontology import service
from othor.ontology.models import OntologyVersion
from othor.ontology.types import validate_body

NOW = dt.datetime(2026, 11, 26, 9, tzinfo=dt.UTC)
TODAY = dt.date(2026, 11, 26)


# --- code: from the name, no model --------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "name", "unit", "way"),
    [
        ("net_revenue", "Net revenue", "inr", "up"),
        ("order_book", "Order book", "inr", "up"),
        ("average_order_value", "Average order value", "inr", "up"),
        ("cash_balance", "Cash balance", "inr", "up"),
        ("active_customers", "Active customers", "count", "up"),
        ("gross_margin_per_metre", "Gross margin per metre", "inr_per_metre", "up"),
        ("collections", "Collections", "inr", "up"),
        ("leads", "New leads", "count", "up"),
        ("premium", "Premium written", "inr", "up"),
        ("cogs", "Cost of goods", "inr", "down"),
        ("freight", "Freight expense", "inr", "down"),
        ("returns_rate", "Returns rate", "percent", "down"),
        ("dispatch_time", "Dispatch time", "days", "down"),
        ("dso", "DSO", "days", "down"),
        ("receivables_share_over_60", "Share over 60 days", "percent", "down"),
        ("days_to_collect", "Days to collect", "days", "down"),  # a down word beats collect
        ("lead_time", "Lead time", "days", "down"),  # time beats lead
        ("pending_orders", "Pending orders", "count", "down"),
        ("complaints", "Customer complaints", "count", "down"),
        ("lapses", "Policy lapses", "count", "down"),
        ("cancellations", "Cancellations", "count", "down"),
        ("export_share", "Export share", "percent", None),  # a share: Othor AI
        ("finished_stock", "Finished stock (days of sales)", "days", None),  # a stock: neither
        ("metres_dispatched", "Metres dispatched", "metres", None),
        ("win_rate", "Win rate", "percent", None),
        ("on_time", "On-time delivery", "percent", "up"),  # on-time is not a time (#169)
        ("on_time_rate", "On-time delivery", "percent", "up"),  # no \b between time and _rate
        ("delivered_on_time", "Delivered on time", "percent", "up"),
        ("depot_stockouts", "Depot stock-outs", "count", "down"),  # a stock-out is plainly bad
        ("stock_outs", "Stock outs", "count", "down"),
        ("out_of_stock_days", "Days out of stock", "days", "down"),
        ("tio2_cover_days", "TiO2 cover (days)", "days", None),  # more cover is safer: unclear
        ("dealer_stock_days", "Dealer stock days", "days", None),
        # a word that says something bad happened beats a good subject (#169, indigo2)
        ("customers_paying_late", "Customers paying late", "count", "down"),
        ("overdue_invoices", "Overdue invoices", "count", "down"),
        ("late_deliveries", "Late deliveries", "count", "down"),
        ("returns", "Returns", "count", "down"),
        ("unpaid_orders", "Unpaid orders", "count", "down"),
        ("delayed_orders", "Delayed orders", "count", "down"),
        ("missed_sales_calls", "Missed sales calls", "count", "down"),
        ("latest_sales", "Latest sales", "inr", "up"),  # 'latest' is not 'late'
        ("orders_on_time", "Orders delivered on time", "percent", "up"),
    ],
)
def test_code_reads_the_plain_way_from_the_name(key, name, unit, way):
    assert gd.from_name(key, {"name": name, "unit": unit}) == way


def test_a_goal_on_the_number_s_own_month_copy_sets_it():
    """#169: a goal kept on a copy of a number at another grain (`rework_hours_month`, or one
    in its family, or a bare formula over it) gives the base number its way in the directions
    pass; an unrelated number's goal doesn't, and two copies that disagree set nothing."""
    goals = [{"metric": "rework_hours_month", "direction": "at_most", "key": "rework_hours_90"}]
    metrics = {
        "rework_hours": {"name": "Rework hours", "unit": "count"},
        "rework_hours_month": {"name": "Rework hours (month)", "unit": "count"},
        "rework_cost": {"name": "Rework cost", "unit": "inr"},
    }
    assert gd.goal_way(goals, "rework_hours") is None  # the night's rule: the number's own goals
    assert gd.goal_way(goals, "rework_hours", metrics) == "down"
    assert gd.goal_way(goals, "rework_cost", metrics) is None
    fam = {"q": {"name": "QC"}, "qc_m": {"name": "QC by month", "family": "q"}}
    assert gd.goal_way([{"metric": "qc_m", "direction": "at_least"}], "q", fam) == "up"
    ref = {"q": {"name": "QC"}, "x": {"name": "QC month", "formula": {"metric": "q"}}}
    assert gd.goal_way([{"metric": "x", "direction": "at_least"}], "q", ref) == "up"
    both = [
        {"metric": "rework_hours_month", "direction": "at_most"},
        {"metric": "rework_hours", "direction": "at_least"},
    ]
    assert gd.goal_way(both, "rework_hours", metrics) is None


def test_goal_suggestions_still_read_lower_is_better():
    from othor.ontology.goal_suggest import plainly_higher_good

    base = {"kind": "flow", "unit": "inr"}
    assert plainly_higher_good("net_revenue", {**base, "name": "Net revenue"})
    assert not plainly_higher_good("cogs", {**base, "name": "Cost of goods"})
    assert not plainly_higher_good("late_fees", {**base, "name": "Overdue charges"})


def test_a_range_is_its_p10_p90_rounded_never_shrunk():
    values = [Decimal(x) for x in (17, 18.3, 19, 20, 21, 22, 23, 24, 25, 26.4, 30)]
    lo, hi = gd.usual_range(values)
    assert lo <= Decimal("18.3") and hi >= Decimal("26.4")
    assert (lo, hi) == (Decimal("18"), Decimal("27"))
    assert gd.round_bounds(0.0312, 0.0518) == (Decimal("0.031"), Decimal("0.052"))
    assert gd.usual_range([Decimal(1)] * 3) is None  # too few
    assert gd.usual_range([Decimal(5)] * 12) is None  # no spread


def test_the_body_validates_a_range():
    body = {"name": "Stock", "unit": "days", "kind": "snapshot", "formula": {"metric": "x"}}
    ok = validate_body(
        "metric", gd.body_with(body, "range", low="18", high="26", by="you", at=TODAY)
    )
    assert (ok["good_when"], ok["good_low"], ok["good_high"]) == ("range", "18", "26")
    assert ok["good_by"] == "you" and ok["good_at"] == "2026-11-26"
    with pytest.raises(ValueError):
        gd.body_with(body, "range", low="26", high="18", by="you", at=None)
    with pytest.raises(ValueError):
        validate_body("metric", {**body, "good_when": "range"})  # no ends
    with pytest.raises(ValueError):
        validate_body("metric", {**body, "good_when": "up", "good_low": "1", "good_high": "2"})
    # unset: nothing written, so a metric's canonical body (and every spec hash) is as before
    assert not any(k.startswith("good_") for k in validate_body("metric", body))


def test_a_range_is_not_offered_on_a_total_over_a_period():
    flow = {"unit": "inr", "kind": "flow"}
    assert not gd.can_range(flow) and "range" not in dict(gd.choices(flow))
    assert gd.can_range({"unit": "days", "kind": "flow"})
    assert gd.can_range({"unit": "inr", "kind": "snapshot"})
    assert gd.of_metric({**flow, "good_when": "range", "good_low": "1", "good_high": "2"}) is None


def test_a_goal_wins():
    goals = [{"metric": "dso", "direction": "at_most", "key": "g"}]
    m = {"dso": {"good_when": "up"}}
    assert gd.effective(m, goals, "dso") == {"way": "down", "from": "goal"}
    assert gd.effective(m, [], "dso") == {"way": "up", "from": "setting"}
    assert gd.effective({}, [], "dso") is None


# --- written with the Business Model ----------------------------------------------------------


def _body(s, key):
    return next(r for r in service.active(s, ["metric"]) if r.key == key).body


def test_the_sample_numbers_got_theirs_from_their_names(world):
    with world.sf() as s, tenant_scope(world.cid):
        for key, way in (
            ("net_revenue", "up"),
            ("order_book", "up"),
            ("cash_balance", "up"),
            ("average_order_value", "up"),
            ("cogs", "down"),
            ("dso", "down"),
            ("receivables_share_over_60", "down"),
        ):
            b = _body(s, key)
            assert (b.get("good_when"), b.get("good_by")) == (way, "name"), key
        assert "good_when" not in _body(s, "export_share")  # unclear: Othor AI, or none


def test_an_edit_that_says_nothing_keeps_it_and_undo_puts_it_back(world):
    with world.sf() as s, tenant_scope(world.cid):
        before = dict(_body(s, "export_share"))
        set_ = gd.body_with(before, "watch", by="you", at=TODAY)
        v1 = service.apply(s, [service.put("metric", "export_share", set_)], actor="o", reason="x")
        edited = {k: val for k, val in _body(s, "export_share").items() if not k.startswith("good")}
        service.apply(
            s,
            [service.put("metric", "export_share", {**edited, "description": "Exports"})],
            actor="o",
            reason="description",
        )
        assert _body(s, "export_share")["good_when"] == "watch"  # kept
        service.undo(s, v1.number, actor="o")
        assert "good_when" not in _body(s, "export_share")  # exactly as before


def test_the_spec_carries_it_and_the_definition_does_not_change(world):
    from othor.ontology.compiler import compile_version
    from othor.ontology.compiler.build import NOT_MEANING

    assert {"good_when", "good_low", "good_high", "good_by", "good_at"} <= NOT_MEANING
    with world.sf() as s, tenant_scope(world.cid):
        spec = compile_version(s, world.company(s), actor="o")
        m = spec.compiled["metrics"]
        assert m["order_book"]["good_when"] == "up" and "good_by" not in m["order_book"]
        assert "good_when" not in m["export_share"]


# --- Othor AI's suggestions, as drafts --------------------------------------------------------


class Scripted:
    name = "fake"
    configured = True

    def __init__(self, out: dict) -> None:
        self.out = out
        self.sent: list = []

    def call(self, system, messages, schema, max_tokens=0):
        self.sent.append(messages)
        return ProviderReply(json.dumps(self.out), "fake-model", 10, 10)


def _unset(world, keys):
    with world.sf() as s, tenant_scope(world.cid):
        changes = [
            service.put(
                "metric",
                r.key,
                {k: v for k, v in r.body.items() if not k.startswith("good_")},
                exact=True,
            )
            for r in service.active(s, ["metric"])
            if r.key in keys
        ]
        service.apply(s, changes, actor="o", reason="before 0.40")
        s.commit()


def _stock_points():
    days = [TODAY - dt.timedelta(days=30 * i) for i in range(12)]
    return [
        Point("export_share", "month", "", None, d, Decimal(str(v)))
        for d, v in zip(
            days,
            (0.031, 0.033, 0.035, 0.036, 0.038, 0.04, 0.041, 0.043, 0.045, 0.047, 0.049, 0.05),
            strict=True,
        )
    ]


def _add_leads(world):
    """An existing company's number added before 0.40: 'Leads created', no good direction."""
    with world.sf() as s, tenant_scope(world.cid):
        rec = next(r for r in service.active(s, ["metric"]) if r.key == "orders")
        body = {k: v for k, v in rec.body.items() if not k.startswith("good_")}
        service.apply(
            s,
            [service.put("metric", "leads_created", {**body, "name": "Leads created"}, exact=True)],
            actor="o",
            reason="before 0.40",
        )
        s.commit()


def test_code_s_choices_are_applied_in_one_version_othor_ai_s_are_drafts(world):
    """Owner, 26 Nov 2026 (option a): code's choice is applied as for a new number, in one
    version with its events; the owner's own choice is never touched; an unclear number is an
    Othor AI draft."""
    _unset(world, {"net_revenue", "returns_rate", "export_share", "metres_dispatched"})
    _add_leads(world)
    with world.sf() as s, tenant_scope(world.cid):
        directions_ai.set_direction(
            s,
            "metres_dispatched",
            "watch",
            low=None,
            high=None,
            actor="owner",
            today=TODAY,
            now=NOW,
        )
        s.commit()
    fake = Scripted(
        {
            "directions": [
                {"key": "export_share", "choice": "watch", "reason": "Up 12% is great."},
                {"key": "metres_dispatched", "choice": "up", "reason": "x"},  # the owner's
                {"key": "made_up", "choice": "up", "reason": "x"},
            ]
        }
    )
    gw = ModelGateway(world.sf, fake)
    with world.sf() as s, tenant_scope(world.cid):
        before = service.current_number(s)
        out = directions_ai.suggest(s, gw, world.cid, spec={}, points=[], today=TODAY)
        assert out.version == before + 1 == service.current_number(s)  # one version
        assert out.applied == ["leads_created", "net_revenue", "returns_rate"]
        v = s.scalars(sa.select(OntologyVersion).where(OntologyVersion.number == out.version)).one()
        assert v.reason == "Good direction from the numbers' names"
        for key, way in (("leads_created", "up"), ("net_revenue", "up"), ("returns_rate", "down")):
            b = _body(s, key)
            assert (b["good_when"], b["good_by"]) == (way, "name"), key
        evs = s.scalars(
            sa.select(Event).where(Event.action == "ontology.good_direction_changed")
        ).all()
        assert {e.object_id for e in evs} >= {"leads_created", "net_revenue", "returns_rate"}
        # the owner's choice stays theirs
        b = _body(s, "metres_dispatched")
        assert (b["good_when"], b["good_by"]) == ("watch", "you")
        # the unclear one: an Othor AI draft, low, its reason replaced (it had a number)
        (p,) = out.drafts
        assert p.status == "open" and "good_when" not in _body(s, "export_share")
        assert p.evidence == {
            **p.evidence,
            "metric": "export_share",
            "by": "othor_ai",
            "way": "watch",
            "confidence": "low",
            "prompt": "good_direction@v1",
            "reason": directions_ai.REASON_AI,
        }
        # asked once: never again
        again = directions_ai.suggest(s, None, world.cid, spec={}, points=[], today=TODAY)
        assert again.applied == [] and again.drafts == [] and again.version is None
        # Undo takes the pass back
        service.undo(s, out.version, actor="owner")
        assert "good_when" not in _body(s, "leads_created")
        s.commit()
    sent = json.dumps(fake.sent)
    assert "export_share" in sent and "net_revenue" not in sent  # code's never go to the model
    for no in ("value", "rows", "points", "table", "measure", "formula"):
        assert f'"{no}"' not in sent


def test_a_range_s_ends_are_computed_never_the_model_s(world):
    _unset(world, {"export_share"})
    fake = Scripted(
        {"directions": [{"key": "export_share", "choice": "range", "reason": "Both ends hurt."}]}
    )
    with world.sf() as s, tenant_scope(world.cid):
        out = directions_ai.suggest(
            s, ModelGateway(world.sf, fake), world.cid, spec={}, points=_stock_points(), today=TODAY
        )
        (p,) = out.drafts
        lo, hi = gd.usual_range([x.value for x in _stock_points()])
        assert p.evidence["way"] == "range" and p.evidence["by"] == "othor_ai"
        assert (p.evidence["low"], p.evidence["high"]) == (f"{lo:f}", f"{hi:f}")


def test_no_model_code_only_and_a_goal_s_way_is_applied(world):
    _unset(world, {"net_revenue", "export_share", "dso"})
    with world.sf() as s, tenant_scope(world.cid):
        gw = ModelGateway(world.sf, TemplateProvider())
        goals = {"forecast": {"goals": [{"metric": "dso", "direction": "at_most", "key": "g"}]}}
        out = directions_ai.suggest(s, gw, world.cid, spec=goals, points=[], today=TODAY)
        assert out.applied == ["dso", "net_revenue"] and out.drafts == []
        assert _body(s, "dso")["good_when"] == "down"
        assert "good_when" not in _body(s, "export_share")  # unclear, no model: unset


def test_the_pass_reads_a_goal_on_a_month_copy(world):
    """#169: a goal on `<key>_month` gives the base number its way when the pass runs."""
    _unset(world, {"dso"})
    with world.sf() as s, tenant_scope(world.cid):
        rec = next(r for r in service.active(s, ["metric"]) if r.key == "dso")
        body = {k: v for k, v in rec.body.items() if not k.startswith("good_")}
        service.apply(
            s,
            [service.put("metric", "dso_month", {**body, "good_when": "watch"}, exact=True)],
            actor="o",
            reason="a month copy",
        )
        goals = {"forecast": {"goals": [{"metric": "dso_month", "direction": "at_least"}]}}
        out = directions_ai.suggest(s, None, world.cid, spec=goals, points=[], today=TODAY)
        assert "dso" in out.applied
        assert _body(s, "dso")["good_when"] == "up"  # the goal's way, not the name's "down"


def test_accept_sets_it_with_who_and_undo_takes_it_back(world):
    _unset(world, {"export_share", "net_revenue"})
    fake = Scripted({"directions": [{"key": "export_share", "choice": "watch", "reason": "r"}]})
    with world.sf() as s, tenant_scope(world.cid):
        made = directions_ai.suggest(
            s, ModelGateway(world.sf, fake), world.cid, spec={}, points=[], today=TODAY
        ).drafts
        p = next(x for x in made if x.evidence["metric"] == "export_share")
        proposals.decide(s, p, accept=True, actor="owner", now=NOW)
        b = _body(s, "export_share")
        assert (b["good_when"], b["good_by"]) == ("watch", "othor_ai")
        ev = s.scalars(
            sa.select(Event).where(
                Event.action == "ontology.good_direction_changed", Event.object_id == "export_share"
            )
        ).one()
        assert ev.before == {} and ev.after["good_when"] == "watch"
        proposals.undo(s, p, actor="owner", now=NOW)
        assert "good_when" not in _body(s, "export_share") and p.status == "open"
        # the owner picks another way on the row: it is theirs
        p.evidence = {**p.evidence, "chosen": {"way": "up", "at": "2026-11-26"}}
        proposals.decide(s, p, accept=True, actor="owner", now=NOW)
        b = _body(s, "export_share")
        assert (b["good_when"], b["good_by"], b["good_at"]) == ("up", "you", "2026-11-26")


def test_the_panel_sets_it_and_closes_the_suggestion(world):
    _unset(world, {"export_share"})
    fake = Scripted({"directions": [{"key": "export_share", "choice": "watch", "reason": "r"}]})
    with world.sf() as s, tenant_scope(world.cid):
        (p,) = directions_ai.suggest(
            s, ModelGateway(world.sf, fake), world.cid, spec={}, points=[], today=TODAY
        ).drafts
        v = directions_ai.set_direction(
            s,
            "export_share",
            "range",
            low=Decimal("0.2"),
            high=Decimal("0.3"),
            actor="owner",
            today=TODAY,
            now=NOW,
        )
        assert v is not None
        b = _body(s, "export_share")
        assert (b["good_when"], b["good_low"], b["good_high"], b["good_by"]) == (
            "range",
            "0.2",
            "0.3",
            "you",
        )
        assert p.status == "declined"
        with pytest.raises(ValueError):  # a total over a period has no range
            directions_ai.set_direction(
                s,
                "net_revenue",
                "range",
                low=Decimal(1),
                high=Decimal(2),
                actor="owner",
                today=TODAY,
                now=NOW,
            )
