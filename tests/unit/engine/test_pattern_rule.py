# SPDX-License-Identifier: Apache-2.0
"""Known patterns cover only their own numbers (#250, 0.45). The compiled spec carries
`pattern_rule: 2`; a spec without it (every run before 0.45) keeps the old rule, so old runs
replay byte for byte.

Rule 2: a pattern that names numbers covers those; one that names a plant or an entity covers
that place's numbers; one that names neither covers none. A day or week is covered when the
pattern's dates (with its settle-by) hold at least 4 of its 7 days."""

from __future__ import annotations

import datetime as dt

from othor.engine.detect import pattern_applies
from othor.engine.detect import run as detect_run
from tests.detectors.synth import context, points, spec

WEEK = dt.date(2026, 12, 21)  # Mon 21 – Sun 27 Dec


def _doc(rule: int | None, pattern: dict) -> dict:
    doc = spec(
        rev={"name": "Net revenue", "unit": "inr", "kind": "flow", "breakdowns": ["plant"]},
        owed={"name": "Receivables over 60 days", "unit": "inr", "kind": "flow"},
    )
    doc["forecast"] = {"headline": ["rev", "owed"]}
    doc["suppressions"] = [{"key": "p", "name": "The push", "confirmed": True, **pattern}]
    if rule is not None:
        doc["pattern_rule"] = rule
    return doc


QE = {"window": {"kind": "quarter_end_days", "days": 5}}  # 27–31 Dec


def _applies(rule: int | None, pattern: dict, metric: str, value=None, entities=()) -> bool:
    c = context(_doc(rule, pattern), [])
    return pattern_applies(c, c.spec["suppressions"][0], metric, value, list(entities))


def test_without_the_marker_a_pattern_naming_no_numbers_covers_every_number():
    assert _applies(None, QE, "owed") and _applies(None, QE, "rev")


def test_rule_2_a_pattern_naming_no_numbers_and_no_place_covers_none():
    assert not _applies(2, QE, "owed") and not _applies(2, QE, "rev")


def test_rule_2_a_pattern_naming_numbers_covers_only_those():
    p = {**QE, "metrics": ["rev"]}
    assert _applies(2, p, "rev") and not _applies(2, p, "owed")


def test_rule_2_a_place_still_covers_its_own_numbers():
    shut = {"window": {"kind": "annual", "start": "08-10", "end": "08-24"}, "plant": "Surat"}
    assert _applies(2, shut, "rev", "Surat")
    assert _applies(2, shut, "rev")  # the total of a metric broken down by plant
    assert not _applies(2, shut, "owed")  # not broken down by plant
    pause = {"window": {"kind": "range", "start": "2026-10-09", "end": "2026-12-01"}}
    pause["entity"] = "Skarfab"
    assert _applies(2, pause, "rev", None, ["Skarfab"])
    assert not _applies(2, pause, "rev", None, ["Ravira"])


def _breach(rule: int | None, pattern: dict, week: dt.date = WEEK):
    """A weekly breach on `rev` in `week`, against its stored forecast."""
    doc = _doc(rule, pattern)
    weeks = [week - dt.timedelta(weeks=i) for i in range(5, 0, -1)] + [week]
    c = context(doc, points("rev", "week", weeks, [10_000_000] * 5 + [16_000_000]))
    rec = {
        "series": "rev|week",
        "metric": "rev",
        "grain": "week",
        "period": week.isoformat(),
        "as_of": (week - dt.timedelta(days=1)).isoformat(),
        "point": "10000000",
        "lower": "9000000",
        "upper": "11000000",
        "method": "ETS(A,N,N)",
        "reconstructed": False,
    }
    c.forecasts = {"of_record": [rec]}
    return next(x for x in detect_run(c).results if x.detector == "forecast_breach")


def test_without_the_marker_one_day_of_overlap_covers_a_week():
    # the quarter-end's 27 Dec is the week's last day
    r = _breach(None, {**QE, "metrics": ["rev"]})
    assert not r.passed and r.reason.startswith("suppressed by The push")


def test_rule_2_one_day_of_overlap_does_not_cover_a_week():
    r = _breach(2, {**QE, "metrics": ["rev"]})
    assert r.passed and "covered" not in r.slots


def test_rule_2_a_week_mostly_inside_the_dates_is_covered():
    # 24–31 Dec holds Thu 24 – Sun 27: four of the week's seven days
    p = {
        "window": {"kind": "range", "start": "2026-12-24", "end": "2026-12-31"},
        "metrics": ["rev"],
    }
    r = _breach(2, p)
    assert not r.passed and r.slots["covered"]["pattern"] == "p"
    # 25–31 Dec holds three: not covered
    p3 = {**p, "window": {"kind": "range", "start": "2026-12-25", "end": "2026-12-31"}}
    assert _breach(2, p3).passed


def test_rule_2_the_settle_by_period_counts_toward_the_days_held():
    # the window ends Tue 22 Dec; settling by 2 days holds Mon 21 – Thu 24
    p = {
        "window": {"kind": "range", "start": "2026-12-15", "end": "2026-12-22"},
        "settle_days": 2,
        "metrics": ["rev"],
    }
    assert not _breach(2, p).passed
    assert _breach(2, {**p, "settle_days": 1}).passed
