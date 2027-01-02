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


# --- a period one source is missing isn't compared (version 2, #335) ----------------------------


def _months(erp, mis):
    """Monthly ERP and MIS totals by month number, as `probes.assemble` builds them."""
    from othor.engine.probes import _period_rows

    vals = {
        "a": {f"2026-{m:02d}-01": str(v) for m, v in erp.items()},
        "b": {f"2026-{m:02d}-01": str(v) for m, v in mis.items()},
    }
    return {
        "reconcile": [
            {
                "key": "erp_mis",
                "kind": "periods",
                "a_label": "ERP",
                "b_label": "MIS",
                "rows": _period_rows(vals),
                "a_periods": sorted(vals["a"]),
                "b_periods": sorted(vals["b"]),
            }
        ]
    }


SAME = {8: 15_000_000, 9: 15_000_000}


def test_a_month_one_source_lost_is_named_and_not_compared():
    (r,), cov = run(context(spec(), [], _months({**SAME, 10: 15_000_000}, SAME)))
    assert r.version == "2" and float(r.p_value) == 1 and cov.status == "partly"
    assert [e["period"] for e in r.evidence] == ["2026-09-01"]  # never August in its place
    assert r.slots["not_compared"] == [{"period": "2026-10-01", "missing": "MIS"}]
    assert r.reason == "not compared: no MIS figure for 2026-10-01"
    (r,), _ = run(context(spec(), [], _months(SAME, {**SAME, 10: 15_000_000})))
    assert r.slots["not_compared"] == [{"period": "2026-10-01", "missing": "ERP"}]


def test_a_mismatch_in_the_month_both_have_still_fires_beside_a_missing_one():
    erp, mis = {**SAME, 10: 15_000_000}, {8: 15_000_000, 9: 14_200_000}
    (r,), _ = run(context(spec(), [], _months(erp, mis)))
    assert r.slots["period"] == "2026-09-01" and abs(float(r.money) - 800_000) < 0.01
    assert r.slots["not_compared"] == [{"period": "2026-10-01", "missing": "MIS"}]


def test_version_1_still_compares_the_last_two_months_both_report():
    ctx = context(spec(), [], _months({**SAME, 10: 15_000_000}, SAME))
    ctx.versions = {"cross_source": "1"}
    (r,), _ = run(ctx)
    assert r.version == "1" and [e["period"] for e in r.evidence] == ["2026-08-01", "2026-09-01"]
    assert "not_compared" not in r.slots and r.reason == "the two sources agree within tolerance"


def test_a_check_with_no_month_to_compare_is_not_counted():
    (r,), cov = run(context(spec(), [], _months({**SAME, 10: 15_000_000}, {8: 15_000_000})))
    assert not r.eligible and r.p_value is None and r.evidence == []
    assert r.reason == "not compared: no MIS figure for 2026-09-01; no MIS figure for 2026-10-01"
    assert cov.status == "could_not_run" and (cov.checked, cov.eligible_total) == (0, 1)


def test_coverage_names_each_month_that_wasnt_compared():
    _, cov = run(context(spec(), [], _months({**SAME, 10: 15_000_000}, SAME)))
    assert cov.status == "partly" and (cov.checked, cov.eligible_total) == (1, 1)
    assert cov.notes == ("erp_mis · 2026-10-01: no MIS figure",)
