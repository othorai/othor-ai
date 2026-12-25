# SPDX-License-Identifier: Apache-2.0
"""Net hiding gross: offsetting regional moves under a flat total fire; parts that move with
the total don't. Money: the largest fall."""

import datetime as dt

import numpy as np

from othor.engine.detectors.net_hiding_gross import run
from tests.detectors.synth import context, noise, points, spec

MONTHS = [dt.date(2024 + (m + 3) // 12, (m + 3) % 12 + 1, 1) for m in range(31)]  # Apr 24 → Oct 26


def _ctx(south, west, north):
    sp = spec(rev={"kind": "flow", "unit": "inr", "agg": "sum", "breakdowns": ["region"]})
    pts = (
        points("rev", "month", MONTHS, south, "region", "South")
        + points("rev", "month", MONTHS, west, "region", "West")
        + points("rev", "month", MONTHS, north, "region", "North")
    )
    return context(sp, pts)


def test_offsetting_moves_fire_with_the_fall_as_money():
    s = 28e6 + noise(1, 31, 1.2e6)
    w = 6.5e6 + noise(2, 31, 0.8e6)
    n = 4e6 + noise(3, 31, 0.3e6)
    s[-1] = s[-2] - 14e6
    w[-1] = w[-2] + 12.1e6
    (r,), cov = run(_ctx(s, w, n))
    assert float(r.p_value) < 1e-6 and r.strong and r.entities == ["South", "West"]
    assert abs(float(r.money) - 14e6) / 14e6 < 0.01
    assert r.slots["fall"]["name"] == "South" and cov.status == "ran"


def test_parts_moving_with_the_total_do_not_fire():
    for seed in range(10):
        s = 28e6 + noise(10 + seed, 31, 1.2e6)
        w = 6.5e6 + noise(20 + seed, 31, 0.8e6)
        n = 4e6 + noise(30 + seed, 31, 0.3e6)
        (r,), _ = run(_ctx(s, w, n))
        assert float(r.p_value) > 0.001, seed


def test_a_real_fall_everywhere_is_not_net_hiding_gross():
    s = 28e6 + noise(4, 31, 1.2e6)
    w = 6.5e6 + noise(5, 31, 0.8e6)
    n = 4e6 + noise(6, 31, 0.3e6)
    s[-1] -= 10e6
    w[-1] -= 3e6
    (r,), _ = run(_ctx(s, w, n))
    assert float(r.p_value) == 1 and r.reason == "the headline moved with its parts"
    assert np.isfinite(float(r.statistic))


# --- a part with no row in a month sold nothing (version 2) -------------------------------------


def _parts(ctx_spec, cut_south=1, **values):
    """South's last `cut_south` months have no row at all, as a GROUP BY leaves them."""
    pts = []
    for name, v in values.items():
        n = len(MONTHS) - (cut_south if name == "South" else 0)
        pts += points("rev", "month", MONTHS[:n], v[:n], "region", name)
    return context(ctx_spec, pts)


def _closing():
    """South falls from ₹2 Cr to nothing while North and West rise by ₹1.8 Cr between them."""
    s, n = 20e6 + noise(2, 31, 3e5), 20e6 + noise(1, 31, 3e5)
    w = 10e6 + noise(3, 31, 3e5)
    n[-1], w[-1], s[-1] = n[-2] + 12e6, w[-2] + 6e6, 0.0
    return {"North": n, "South": s, "West": w}


FLOW = {"kind": "flow", "unit": "inr", "agg": "sum", "breakdowns": ["region"]}


def test_a_region_that_stops_selling_is_a_fall_to_zero():
    v = _closing()
    (gone,), _ = run(_parts(spec(rev=FLOW), **v))
    (zero,), _ = run(_parts(spec(rev=FLOW), cut_south=0, **v))
    assert float(gone.p_value) < 1e-6 and gone.entities == ["South", "North"]
    assert abs(float(gone.money) - v["South"][-2]) < 0.01
    assert gone.direction == "down"  # the true net: the total fell
    # no row and a stored 0 say the same thing
    assert (gone.p_value, gone.money, gone.slots) == (zero.p_value, zero.money, zero.slots)


def test_an_older_run_keeps_the_rule_it_was_made_with():
    ctx = _parts(spec(rev=FLOW), **_closing())
    ctx.versions = {"net_hiding_gross": "1"}
    (r,), _ = run(ctx)
    assert r.version == "1" and float(r.p_value) == 1 and "South" not in r.slots["contributions"]


def test_a_value_that_is_there_but_unknown_is_not_zero():
    v = _closing()
    v["South"][-1] = np.nan
    ctx = _parts(spec(rev=FLOW), cut_south=0, **v)
    (r,), _ = run(ctx)
    assert "South" not in r.slots["contributions"]


def test_an_average_with_no_row_is_not_zero():
    (r,), _ = run(_parts(spec(rev={**FLOW, "agg": "avg"}), **_closing()))
    assert "South" not in r.slots["contributions"]


def test_a_derived_sum_reads_a_missing_month_as_zero_and_a_ratio_does_not():
    def ctx(sql):
        parts = {k: FLOW for k in ("gross", "returns")}
        rev = {**FLOW, "type": "derived", "components": ["gross", "returns"]}
        del rev["agg"]
        return _parts(spec(rev={**rev, "queries": {"month:region": sql}}, **parts), **_closing())

    (r,), _ = run(ctx('SELECT ("c0"."value" - "c1"."value") AS "value"'))
    assert r.entities == ["South", "North"]
    (r,), _ = run(ctx('SELECT ("c0"."value" / NULLIF("c1"."value", 0)) AS "value"'))
    assert "South" not in r.slots["contributions"]


def test_a_renamed_region_is_not_a_fall():
    """South's sales go on under a new name: nothing was lost, so nothing is found."""
    s, n, w = 20e6 + noise(2, 31, 3e5), 20e6 + noise(1, 31, 3e5), 10e6 + noise(3, 31, 3e5)
    pts = points("rev", "month", MONTHS[:-1], s[:-1], "region", "South")
    pts += points("rev", "month", MONTHS[-1:], s[-1:], "region", "South zone")
    pts += points("rev", "month", MONTHS, n, "region", "North")
    pts += points("rev", "month", MONTHS, w, "region", "West")
    (r,), _ = run(context(spec(rev=FLOW), pts))
    assert set(r.entities) == {"South", "South zone"} and float(r.p_value) > 0.1


def test_a_region_that_often_sells_nothing_is_usual_for_itself():
    """Its own gaps count as falls to 0 in its history, so one more isn't unusual."""
    v = _closing()
    keep = [i for i in range(30) if i % 3]  # no row every third month, and none in the last
    pts = points("rev", "month", [MONTHS[i] for i in keep], v["South"][keep], "region", "South")
    pts += points("rev", "month", MONTHS, v["North"], "region", "North")
    pts += points("rev", "month", MONTHS, v["West"], "region", "West")
    (r,), _ = run(context(spec(rev=FLOW), pts))
    assert r.slots["fall"]["name"] == "South" and float(r.p_value) > 0.01
