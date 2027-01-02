# SPDX-License-Identifier: Apache-2.0
"""Broken relationship and lead/lag on declared pairs: planted fire, clean twins don't, and
without a pair record each says it needs one."""

import datetime as dt

import numpy as np
from scipy import stats

from othor.engine.detectors.pairs import broken, lead_lag
from tests.detectors.synth import context, noise, points, spec, weeks

W = weeks(80)


def _ctx(a, b, relation):
    sp = spec(
        freight={"kind": "flow", "unit": "inr", "agg": "sum"},
        metres={"kind": "flow", "unit": "metres", "agg": "sum"},
    )
    sp["pairs"] = [{"key": "fm", "a": "freight", "b": "metres", "relation": relation}]
    return context(sp, points("freight", "week", W, a) + points("metres", "week", W, b))


def test_a_relationship_that_held_then_broke_fires_with_excess_money():
    m = 90_000 + noise(1, 80, 15_000)
    f = 4.2 * m + noise(2, 80, 15_000)
    f[-8:] = 4.2 * 90_000 * 1.19 + noise(3, 8, 20_000)  # freight decouples from metres
    (r,), cov = broken(_ctx(f, m, "together"))
    assert float(r.p_value) < 1e-3 and float(r.slots["r_before"]) > 0.85
    assert float(r.slots["r_after"]) < 0.5 and r.money is not None and float(r.money) > 0
    assert cov.status == "ran"


def test_a_relationship_that_holds_does_not_fire():
    for seed in range(10):
        m = 90_000 + noise(10 + seed, 80, 15_000)
        f = 4.2 * m + noise(20 + seed, 80, 15_000)
        (r,), _ = broken(_ctx(f, m, "together"))
        assert float(r.p_value) > 0.001, seed


def test_version_4_names_the_test_it_runs_and_version_3_replays_as_made():
    """0.43.3: the stored parameters said "χ² of residuals"; the test is Chow's predictive-failure
    F-test. Only the label changes; a run made by version 3 keeps its own."""
    m = 90_000 + noise(1, 80, 15_000)
    f = 4.2 * m + noise(2, 80, 15_000)
    f[-8:] = 4.2 * 90_000 * 1.19 + noise(3, 8, 20_000)
    (r,), _ = broken(_ctx(f, m, "together"))
    assert r.version == "7"  # 0.44: the same label
    assert r.params["test"] == "Chow's predictive-failure F-test on the fit before the break"
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "3"}
    (old,), _ = broken(ctx)
    assert old.version == "3" and old.params["test"] == "χ² of residuals vs the fit before"
    v4 = _ctx(f, m, "together")
    v4.versions = {"broken_relationship": "4"}
    (r4,), _ = broken(v4)
    assert (old.p_value, old.money, old.slots) == (r4.p_value, r4.money, r4.slots)


def test_lead_lag_finds_the_lag_and_a_shuffled_twin_does_not():
    lead = 100 + noise(4, 80, 10)
    follow = np.roll(lead, 4) + noise(5, 80, 2)
    (r,), _ = lead_lag(_ctx(lead, follow, "leads"))
    assert r.slots["lag_weeks"] == 4 and float(r.p_value) <= 0.002 and r.money is None
    (r2,), _ = lead_lag(_ctx(100 + noise(6, 80, 10), 100 + noise(7, 80, 10), "leads"))
    assert float(r2.p_value) > 0.01


def test_without_a_pair_record_they_say_what_they_need():
    sp = spec(freight={"kind": "flow", "unit": "inr", "agg": "sum"})
    ctx = context(sp, [])
    for fn in (broken, lead_lag):
        results, cov = fn(ctx)
        assert results == [] and cov.status == "could_not_run" and cov.needs == "pair"


def _spiky():
    """Freight decouples, and one week after the break dispatches few metres at a normal freight
    bill: its own ratio spikes, so the mean of weekly ratios runs far above total over total."""
    m = 90_000 + noise(1, 80, 15_000)
    f = 4.2 * m + noise(2, 80, 15_000)
    f[-8:] = 4.2 * 90_000 * 1.19 + noise(3, 8, 20_000)
    m[-3] = 20_000  # a thin week: its ratio is about four times the others'
    return f, m


def test_168_version_2_reads_the_change_as_total_over_total():
    """#168: freight over metres in total before and after the break (ratio of sums), not the
    mean of weekly ratios that one thin week can carry."""
    import datetime as dt

    from othor.engine.detectors.pairs import BROKEN_VERSION

    f, m = _spiky()
    (r,), _ = broken(_ctx(f, m, "together"))
    assert BROKEN_VERSION == "7" and r.version == "7"
    br = dt.date.fromisoformat(r.slots["break"])
    after = [i for i, w in enumerate(W) if w >= br]
    before = list(range(after[0] - int(r.slots["weeks_before"]), after[0]))[-12:]
    want_before = sum(f[i] for i in before) / sum(m[i] for i in before)
    want_after = sum(f[i] for i in after) / sum(m[i] for i in after)
    assert abs(float(r.slots["ratio_before"]) - want_before) < 1e-5
    assert abs(float(r.slots["ratio_after"]) - want_after) < 1e-5
    change = (want_after - want_before) / want_before
    assert abs(float(r.slots["ratio_change"]) - change) < 1e-5
    # the money is the excess at the old ratio, on the same totals
    months = len(after) * 7 / 30.4375
    per_month = (want_after - want_before) * sum(m[i] for i in after) / months
    assert abs(float(r.slots["money_per_month"]) - per_month) < 0.01


def test_168_a_run_made_by_version_1_keeps_the_mean_of_weekly_ratios():
    """A run sealed before #168 replays as made: version 1's mean of weekly ratios."""
    f, m = _spiky()
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "1"}
    (old,), _ = broken(ctx)
    (new,), _ = broken(_ctx(f, m, "together"))
    assert old.version == "1"
    after = [i for i, w in enumerate(W) if w.isoformat() >= old.slots["break"]]
    before = list(range(after[0] - int(old.slots["weeks_before"]), after[0]))[-12:]
    mean_after = float(np.mean([f[i] / m[i] for i in after]))
    mean_before = float(np.mean([f[i] / m[i] for i in before]))
    assert abs(float(old.slots["ratio_after"]) - mean_after) < 1e-5
    assert abs(float(old.slots["ratio_before"]) - mean_before) < 1e-5
    assert float(old.slots["ratio_change"]) > float(new.slots["ratio_change"])  # the spike
    assert old.slots["r_before"] == new.slots["r_before"]  # the test itself is unchanged
    assert old.p_value == new.p_value


def _broke():
    m = 90_000 + noise(1, 80, 15_000)
    f = 4.2 * m + noise(2, 80, 15_000)
    f[-8:] = 4.2 * 90_000 * 1.19 + noise(3, 8, 20_000)
    return f, m


def test_version_3_measures_the_weeks_together():
    """0.43.1: "tracked together for N weeks" is the stretch that held before the break (72
    weeks here), not the 20 weeks the test reads (versions 3 and 4; 5 says the tested weeks)."""
    f, m = _broke()
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "4"}
    (r,), _ = broken(ctx)
    assert r.version == "4" and r.slots["break"] == r.slots["from"]  # 3 and on
    assert r.slots["weeks_before"] == 20
    assert 60 <= r.slots["weeks_together"] <= 72


def test_version_3_says_no_date_without_a_break(monkeypatch):
    """0.43.1 (the 100-night test): with no break found, the last 8 weeks are still compared,
    but no date is given (before, the date slid a week every week)."""
    from othor.engine.detectors import changepoint

    f, m = _broke()
    monkeypatch.setattr(changepoint, "last_break", lambda _r: None)
    (r,), _ = broken(_ctx(f, m, "together"))
    assert r.slots["break"] is None and r.slots["from"] == W[-8].isoformat()
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "2"}
    (old,), _ = broken(ctx)
    assert old.slots["break"] == W[-8].isoformat() and "weeks_together" not in old.slots
    assert old.p_value == r.p_value and old.money == r.money  # the test is unchanged


def test_lead_lag_keeps_its_version():
    from othor.engine.detectors.pairs import LEADLAG_VERSION

    lead = 100 + noise(4, 80, 10)
    (r,), _ = lead_lag(_ctx(lead, np.roll(lead, 4) + noise(5, 80, 2), "leads"))
    # 2 (owner, 10 Dec 2026): week-to-week changes, its own pool; 1 replays as made
    assert LEADLAG_VERSION == "2" and r.version == "2"
    ctx = _ctx(lead, np.roll(lead, 4) + noise(5, 80, 2), "leads")
    ctx.versions = {"lead_lag": "1"}
    (old,), _ = lead_lag(ctx)
    assert old.version == "1"


def test_version_5_says_the_weeks_the_check_tested():
    """0.43.5 (the 100-night run of 2 Dec): "tracked … for 128 weeks" counted nearly all the
    history, while the check reads the 20 weeks before the break (the chart shows about a
    quarter). From version 5 the weeks together are the weeks the check tested; a run made by
    version 4 keeps the measured stretch, so it replays as made."""
    from othor.engine.detectors.pairs import BROKEN_VERSION

    f, m = _broke()
    (r,), _ = broken(_ctx(f, m, "together"))
    assert BROKEN_VERSION == "7" and r.version == "7"
    assert r.slots["weeks_together"] == r.slots["weeks_before"] == 20
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "4"}
    (old,), _ = broken(ctx)
    assert old.version == "4" and 60 <= old.slots["weeks_together"] <= 72
    assert (old.p_value, old.money) == (r.p_value, r.money)  # the test is unchanged


def test_version_6_measures_its_words_at_the_date_it_reports():
    """#240 (0.44): an open item says the date it opened with ("since"); its r before and after
    and its ratio before and since are measured there, so "+8%" is the gap the chart draws
    between its levels. The test, p and window stay at tonight's break; 5 replays as made."""
    from othor.engine import findings
    from othor.engine.finding_charts import _pair_v2
    from othor.engine.sweep_text import words

    m = 90_000 + noise(1, 80, 15_000)
    f = 4.2 * m + noise(2, 80, 15_000)
    f[-8:] = 4.2 * 90_000 * 1.19 + noise(3, 8, 20_000)
    (tonight,), _ = broken(_ctx(f, m, "together"))
    brk = tonight.slots["break"]
    opened = W[W.index(tonight.window[0]) - 1].isoformat()  # it opened a week earlier
    prev = [
        {
            "fingerprint": findings.fingerprint(tonight),
            "detector": "broken_relationship",
            "version": "5",
            "status": "open",
            "series": tonight.series,
            "slots": {"break": opened},
            "first_seen": {"date": "2026-10-26"},
            "entities": sorted(tonight.entities),
            "direction": "down",
        }
    ]
    ctx = _ctx(f, m, "together")
    ctx.opened = findings.opened_dates(prev)
    assert ctx.opened == {"|".join(tonight.series): opened}
    (r,), _ = broken(ctx)
    assert r.version == "7" and r.slots["break"] == brk  # the test's own break is kept
    same = (tonight.p_value, tonight.statistic, tonight.window)
    assert (r.p_value, r.statistic, r.window) == same
    assert r.slots["ratio_before"] != tonight.slots["ratio_before"]
    assert r.slots["weeks_after"] == tonight.slots["weeks_after"] + 1
    # the words and the chart, from the finding the night writes, name one date and one change
    r.passed = True
    (fd,) = findings.build([r], prev, ctx.run_date)
    assert fd["slots"]["since"] == opened
    i = W.index(dt.date.fromisoformat(opened))
    total = float(np.sum(f[i - 12 : i]) / np.sum(m[i - 12 : i]))
    since = float(np.sum(f[i:]) / np.sum(m[i:]))
    assert abs(float(fd["slots"]["ratio_before"]) - total) < 1e-5
    assert abs(float(fd["slots"]["ratio_after"]) - since) < 1e-5
    rb = float(stats.spearmanr(f[i - 20 : i], m[i - 20 : i]).statistic)
    assert abs(float(fd["slots"]["r_before"]) - rb) < 1e-5
    chart = _pair_v2(fd, ctx.series, ctx.spec)
    assert chart is not None
    region = next(a for a in chart.annotations if a.type == "region")
    levels = [a for a in chart.annotations if a.type == "level"]
    assert region.from_ == opened and levels[1].from_ == opened
    assert [round(a.value, 4) for a in levels] == [round(total, 4), round(since, 4)]
    text = words(fd, ctx.spec)
    assert "decoupled on" in text["title"] and fmt_day(opened) in text["title"]
    # text version 7 (#295): the words say how closely they moved, from the same r the chart's
    # region starts at; the label names no measure
    from othor.engine.sweep_text import together

    assert region.label.endswith(" · moved together less")
    assert f"less: from {together(fd['slots']['r_before'])} to " in text["line"]
    # a run made by version 5 keeps tonight's break for its numbers
    old = _ctx(f, m, "together")
    old.versions, old.opened = {"broken_relationship": "5"}, ctx.opened
    (r5,), _ = broken(old)
    assert r5.slots["ratio_before"] == tonight.slots["ratio_before"]
    assert r5.slots["r_before"] == tonight.slots["r_before"]


def fmt_day(iso: str) -> str:
    from othor.core import fmt

    return fmt.day_month(dt.date.fromisoformat(iso))


def _held():
    m = 90_000 + noise(1, 80, 15_000)
    return 4.2 * m + noise(2, 80, 15_000), m


def _without(a, b, gone):
    """The pair's context with no rows at all for the second number in the weeks `gone`."""
    ctx = _ctx(a, b, "together")
    weeks_b = [w for i, w in enumerate(W) if i not in gone]
    values_b = [v for i, v in enumerate(b) if i not in gone]
    pts = points("freight", "week", W, a) + points("metres", "week", weeks_b, values_b)
    return context(ctx.spec, pts)


def test_305_a_week_the_second_number_is_0_reads_as_a_week_with_no_rows():
    """#305: a 0 has no ratio. In the last 16 weeks it stopped the night (PELT got a NaN)."""
    for make in (_held, _broke):
        for back in (*range(1, 17), 20, 30):
            f, m = make()
            m[-back] = 0
            (zero,), _ = broken(_ctx(f, m, "together"))
            (gap,), _ = broken(_without(f, m, {80 - back}))
            assert zero.eligible and zero.as_json() == gap.as_json(), back


def test_305_one_zero_week_neither_fires_nor_hides_a_break():
    for back in (1, 3, 10):
        f, m = _held()
        m[-back] = 0
        (r,), _ = broken(_ctx(f, m, "together"))
        assert float(r.p_value) > 0.001 and not r.strong, back
        f, m = _broke()
        m[-back] = 0
        (r,), _ = broken(_ctx(f, m, "together"))
        assert float(r.p_value) < 1e-3 and r.money is not None, back


def test_305_mostly_zero_lately_is_not_tested():
    for gone in (range(71, 80), range(60, 80), range(80)):
        f, m = _held()
        m[list(gone)] = 0
        (r,), cov = broken(_ctx(f, m, "together"))
        assert not r.eligible and r.p_value is None and r.money is None, gone
        assert "0 in more than half of the last 16 weeks" in r.reason
        assert cov.checked == 0
    f, m = _held()
    m[72:] = 0  # half of the last 16: still tested, on the weeks that have a ratio
    (r,), _ = broken(_ctx(f, m, "together"))
    assert r.eligible and r.p_value is not None


def test_305_the_night_runs_with_a_zero_week():
    from othor.engine import detect

    f, m = _held()
    m[-3] = 0
    detect.run(_ctx(f, m, "together"))


def test_305_version_6_keeps_the_zero_week_and_replays_as_made():
    """A night made by 6 had its zero week, if any, before the last 16: it was in the fit."""
    f, m = _broke()
    m[-20] = 0
    ctx = _ctx(f, m, "together")
    ctx.versions = {"broken_relationship": "6"}
    (old,), _ = broken(ctx)
    (new,), _ = broken(_ctx(f, m, "together"))
    assert old.version == "6" and new.version == "7"
    assert old.p_value != new.p_value
