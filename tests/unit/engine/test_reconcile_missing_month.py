# SPDX-License-Identifier: Apache-2.0
"""#335: an open reconciliation isn't closed when one source loses the month. The October ERP
and MIS totals disagree by ₹8 L on 2 Nov; on 3 Nov the October MIS figure is gone. Cross-source 2
says October couldn't be compared, and `findings.build` keeps the finding open with that note;
the brief doesn't say the two sources agree again. A real correction still resolves it."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.engine import detect, findings, probes
from othor.engine.detectors.base import Context, SeriesIndex
from othor.engine.store import Point

RULE = {
    "key": "erp_mis",
    "kind": "periods",
    "grain": "month",
    "a": "erp_revenue",
    "b": "mis_revenue",
    "a_label": "ERP",
    "b_label": "MIS",
}
SPEC = {"metrics": {}, "detectors": {"materiality_inr": "500000"}, "probes": {"reconcile": [RULE]}}


def _night(day, erp, mis, previous, versions=None):
    """One night's findings from the months each source has (month number → ₹)."""
    pts = [
        Point(metric, "month", "", None, dt.date(2026, m, 1), Decimal(v))
        for metric, months in (("erp_revenue", erp), ("mis_revenue", mis))
        for m, v in months.items()
    ]
    run_date = dt.date(2026, 11, day)
    ctx = Context(
        SPEC, "h", run_date, SeriesIndex(pts), probes.assemble(SPEC["probes"], {}, [], pts)
    )
    ctx.versions = versions or {}
    return findings.build(detect.run(ctx).results, previous, run_date)


SAME = {8: 15_000_000, 9: 15_000_000}
ERP = {**SAME, 10: 15_000_000}
MIS = {**SAME, 10: 14_200_000}


def test_a_month_one_source_lost_keeps_the_finding_open_with_the_note():
    (first,) = _night(2, ERP, MIS, [])
    assert first["status"] == "open" and first["money"] == "800000.00"
    (kept,) = _night(3, ERP, SAME, [first])
    assert kept["status"] == "open" and kept["change"] == "Open · day 2"
    assert kept["fingerprint"] == first["fingerprint"] and kept["money"] == first["money"]
    assert kept["slots"]["not_compared"] == {"period": "2026-10-01", "missing": "MIS"}
    # the MIS figure is back and still wrong: the same finding, a night older
    (again,) = _night(4, ERP, MIS, [kept])
    assert again["status"] == "open" and again["days_open"] == 3


def test_a_missing_erp_month_keeps_it_open_too():
    (first,) = _night(2, ERP, MIS, [])
    (kept,) = _night(3, SAME, MIS, [first])
    assert kept["status"] == "open"
    assert kept["slots"]["not_compared"] == {"period": "2026-10-01", "missing": "ERP"}


def test_a_real_correction_still_resolves_it():
    (first,) = _night(2, ERP, MIS, [])
    (kept,) = _night(3, ERP, SAME, [first])
    (fixed,) = _night(4, ERP, ERP, [kept])
    assert fixed["status"] == "resolved"
    assert fixed["resolved"]["reason"] == "Cleared by data · the two sources agree within tolerance"


def test_a_first_night_with_a_missing_month_opens_nothing():
    assert _night(3, ERP, SAME, []) == []


def test_a_night_made_by_version_1_resolves_it_as_it_did():
    (first,) = _night(2, ERP, MIS, [], {"cross_source": "1"})
    (gone,) = _night(3, ERP, SAME, [first], {"cross_source": "1"})
    assert gone["status"] == "resolved"


def test_a_lost_month_stays_open_beside_another_month_firing():
    """The month before fires the other way while October is missing: both stay open."""
    (first,) = _night(2, ERP, MIS, [])
    found = _night(3, ERP, {8: 15_000_000, 9: 15_800_000}, [first])
    kept = next(f for f in found if f["fingerprint"] == first["fingerprint"])
    assert kept["status"] == "open"
    assert kept["slots"]["not_compared"] == {"period": "2026-10-01", "missing": "MIS"}
    (sept,) = [f for f in found if f["fingerprint"] != first["fingerprint"]]
    assert sept["status"] == "open" and sept["slots"]["period"] == "2026-09-01"


def test_sweep_says_the_amount_is_the_last_comparison():
    from othor.engine import sweep_text

    (first,) = _night(2, ERP, MIS, [])
    (kept,) = _night(3, ERP, SAME, [first])
    line = sweep_text._cross(kept, SPEC)["line"]
    assert line.startswith("Last compared: ")
    assert line.endswith("No MIS figure tonight, so it isn't compared.")
    assert not sweep_text._cross(first, SPEC)["line"].startswith("Last compared")
