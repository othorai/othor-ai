# SPDX-License-Identifier: Apache-2.0
"""Cross-source contradiction: unmatched keys and periods that disagree beyond tolerance and the
floor are Needs confirmation with the difference as money; matching sources don't fire."""

from othor.engine.detectors.cross_source import run
from tests.detectors.synth import context, spec


def test_unmatched_dispatches_need_confirmation():
    unmatched = [[f"SO-{24100 + i}", "2026-09-20", 513_513.51, "Ravira Exports"] for i in range(37)]
    probe = {
        "reconcile": [
            {
                "key": "dispatch_invoice",
                "kind": "keys",
                "lag_days": 30,
                "left_label": "orders dispatched in sales_dw",
                "right_label": "invoices in erp_db",
                "unmatched": unmatched,
                "left_count": 4200,
            }
        ]
    }
    (r,), cov = run(context(spec(), [], probe))
    assert r.state_hint == "needs_confirmation" and r.slots["count"] == 37
    assert abs(float(r.money) - 37 * 513_513.51) < 0.05 and len(r.reasons) == 3
    assert r.evidence[0]["key"].startswith("SO-") and cov.status == "ran"


def test_periods_that_disagree_and_that_agree():
    rows = [["2026-09-01", "48100000", "48100000"], ["2026-10-01", "46200000", "45400000"]]
    probe = {
        "reconcile": [
            {
                "key": "mis_erp",
                "kind": "periods",
                "a_label": "erp_db",
                "b_label": "MIS",
                "rows": rows,
            }
        ]
    }
    (r,), _ = run(context(spec(), [], probe))
    assert r.slots["period"] == "2026-10-01" and abs(float(r.money) - 800_000) < 0.01
    rows[1][2] = "46190000"  # within 0.5% and under the floor
    (r,), _ = run(context(spec(), [], probe))
    assert float(r.p_value) == 1 and r.reason == "the two sources agree within tolerance"
    out, cov = run(context(spec(), [], {}))
    assert out == [] and cov.needs == "reconcile"


def test_the_floor_applies_to_the_total_change_for_the_period():
    """P16 (5 Nov 2026): two late credit notes of ₹2.9 L in one week are one ₹5.8 L difference
    against the MIS, over the ₹5 L floor; one note of ₹2.9 L alone is under it."""
    from decimal import Decimal

    from othor.engine.detect import run as detect_run

    week = 15_000_000
    notes = [290_000, 290_000]

    def probe(late):
        erp = week - sum(late)  # erp_db is short of the credit notes not yet posted
        return {
            "reconcile": [
                {
                    "key": "mis_erp",
                    "kind": "periods",
                    "a_label": "erp_db",
                    "b_label": "MIS",
                    "rows": [
                        ["2026-10-12", str(week), str(week)],
                        ["2026-10-19", str(erp), str(week)],
                    ],
                }
            ]
        }

    (two,), _ = run(context(spec(), [], probe(notes)))
    assert Decimal(two.money) == Decimal("580000.00")
    det = detect_run(context(spec(), [], probe(notes)))
    assert [r.passed for r in det.results if r.detector == "cross_source"] == [True]
    det = detect_run(context(spec(), [], probe(notes[:1])))
    (one,) = [r for r in det.results if r.detector == "cross_source"]
    assert not one.passed  # under the floor: the sources agree within tolerance


def _reconcile_night(day, october, previous=(), version="2", september_mis="15000000"):
    import datetime as dt
    from decimal import Decimal

    from othor.engine import detect, findings, probes
    from othor.engine.detectors.base import Context, SeriesIndex
    from othor.engine.store import Point

    rule = {
        "key": "erp_mis",
        "kind": "periods",
        "grain": "month",
        "a": "erp",
        "b": "mis",
        "a_label": "ERP",
        "b_label": "MIS",
    }
    pts = [
        Point(metric, "month", "", None, dt.date(2026, month, 1), Decimal("15000000"))
        for month in (8, 9)
        for metric in ("erp", "mis")
        if month == 8 or metric == "erp"
    ]
    if september_mis is not None:
        pts.append(Point("mis", "month", "", None, dt.date(2026, 9, 1), Decimal(september_mis)))
    pts += [
        Point(metric, "month", "", None, dt.date(2026, 10, 1), Decimal(value))
        for metric, value in zip(("erp", "mis"), october, strict=True)
        if value is not None
    ]
    probe = probes.assemble({"reconcile": [rule]}, {}, [], pts)
    ctx = Context(
        {"metrics": {}, "detectors": {"materiality_inr": "500000"}},
        "repro",
        dt.date(2026, 11, day),
        SeriesIndex(pts),
        probe,
        versions={"cross_source": version},
    )
    det = detect.run(ctx)
    (r,) = [r for r in det.results if r.detector == "cross_source"]
    (cov,) = [c for c in det.coverage if c.detector == "cross_source"]
    return r, cov, findings.build(det.results, list(previous), ctx.run_date)


def test_missing_period_does_not_clear_an_open_discrepancy():
    r, _, opened = _reconcile_night(2, ("15000000", "14200000"))
    assert r.passed and opened[0]["money"] == "800000.00"

    for figures, missing in [(("15000000", None), "MIS"), ((None, "14200000"), "ERP")]:
        r, cov, carried = _reconcile_night(3, figures, opened)
        assert not r.passed and cov.status == "partly"
        assert [row["period"] for row in r.evidence] == ["2026-09-01"]
        (f,) = carried
        assert f["fingerprint"] == opened[0]["fingerprint"]
        assert f["status"] == "open" and f["money"] == "800000.00"
        assert f["days_open"] == 2 and "resolved" not in f
        assert f["slots"]["uncompared"] == {"2026-10-01": f"2026-10-01: no {missing} figure"}
        assert _reconcile_night(3, figures)[2] == []

        _, _, corrected = _reconcile_night(4, ("15000000", "15000000"), carried)
        assert corrected[0]["status"] == "resolved"
        assert corrected[0]["resolved"]["reason"] == (
            "Cleared by data · the two sources agree within tolerance"
        )

    _, _, unchanged = _reconcile_night(3, ("15000000", "14200000"), opened)
    assert unchanged[0]["status"] == "open"


def test_old_reconciliation_replays_its_original_period_selection():
    _, _, opened = _reconcile_night(2, ("15000000", "14200000"), version="1")
    r, cov, closed = _reconcile_night(3, ("15000000", None), opened, version="1")
    assert r.version == "1" and cov.status == "ran"
    assert [row["period"] for row in r.evidence] == ["2026-08-01", "2026-09-01"]
    assert closed[0]["status"] == "resolved"


def test_missing_period_is_not_reported_as_fixed():
    import datetime as dt

    from othor.briefs import since_week
    from othor.engine import sweep_text

    _, _, opened = _reconcile_night(2, ("15000000", "14200000"))
    _, _, carried = _reconcile_night(3, ("15000000", None), opened)
    spec_doc = {"metrics": {}}
    words = sweep_text.words(carried[0], spec_doc)
    assert "Could not compare tonight: 2026-10-01: no MIS figure." in words["line"]
    brief = since_week.build(spec_doc, {"scope": {}}, dt.date(2026, 11, 3), carried, None, [])
    assert brief is None or not brief["fixed"]



def test_a_new_opposite_discrepancy_does_not_clear_the_missing_period():
    _, _, opened = _reconcile_night(2, ("15000000", "14200000"))
    r, _, items = _reconcile_night(
        3, ("15000000", None), opened, september_mis="15800000"
    )
    assert r.passed and r.slots["period"] == "2026-09-01"
    assert {f["slots"]["period"]: f["status"] for f in items} == {
        "2026-09-01": "open",
        "2026-10-01": "open",
    }


def test_a_same_direction_discrepancy_does_not_overwrite_the_missing_period():
    _, _, opened = _reconcile_night(2, ("15000000", "14200000"))
    r, _, (carried,) = _reconcile_night(
        3, ("15000000", None), opened, september_mis="14100000"
    )
    assert r.passed and r.slots["period"] == "2026-09-01"
    assert carried["status"] == "open" and carried["slots"]["period"] == "2026-10-01"
    assert carried["money"] == opened[0]["money"]
    _, _, (again,) = _reconcile_night(4, ("15000000", "14200000"), [carried])
    assert again["status"] == "open" and again["days_open"] == 3
    assert "uncompared" not in again["slots"]


def test_no_comparable_recent_period_is_not_a_statistical_test():
    _, _, opened = _reconcile_night(2, ("15000000", "14200000"))
    r, cov, (carried,) = _reconcile_night(3, ("15000000", None), opened, september_mis=None)
    assert not r.evidence and not r.eligible and r.p_value is None
    assert cov.status == "could_not_run" and cov.checked == 0
    assert carried["status"] == "open"
