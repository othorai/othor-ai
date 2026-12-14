# SPDX-License-Identifier: Apache-2.0
"""0.45 · Ask Othor AI's figures and periods, from the recorded Ask test (3 Dec 2026), on the
sample's 1 Nov night: a change of a fraction of a day is written as one, never "+0 d" beside a
long bar (#265); "Compare … with last year" after an answer about a week keeps that week (#267)."""

from __future__ import annotations

import re

from othor import tools
from othor.chat import turn as T
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_turn import _ctx
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _weekly_days(s, svc, cid):
    """A number of the sample counted in days, by week (dispatch time)."""
    from othor.ontology import service

    for r in service.active(s, ["metric"]):
        if (r.body.get("unit") == "days") and "dispatch" in r.key:
            return r.key, str(r.body.get("name") or r.key)
    raise AssertionError("the sample has no dispatch time in days")


def test_a_change_of_part_of_a_day_is_never_plus_0_d(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        key, _name = _weekly_days(s, svc, cid)
        why = tools.call(_ctx(s, svc, cid), "why_changed", {"metric": key}, actor="t")
        s.rollback()
    labels = [c["label"] for c in why.chart["categories"]] if why.chart else []
    cells = [c for line in (why.table or {}).get("lines", []) for c in line[1:]]
    said = labels + cells + [v for _, v in why.facts]
    for v in said:
        assert not re.fullmatch(r"[+−]?0 d", v), said
        assert not re.search(r"(up|down) 0 d", v), said
    for c in why.chart["categories"] if why.chart else []:
        if c["value"]:  # a bar drawn has a non-zero label
            assert re.search(r"[1-9]", c["label"]), c


def test_compare_with_last_year_keeps_the_week_it_follows(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        key, name = _weekly_days(s, svc, cid)
        week = "2026-10-12"
        why = tools.call(ctx, "why_changed", {"metric": key, "period": week}, actor="t")
        assert why.focus["period"] == week
        ask = [c["text"] for c in why.chips if "last year" in c["text"]]
        # the question names the week, so whoever answers it (model or code) keeps it
        assert ask and all("week of 12 Oct" in t for t in ask), ask
        # code's routing (no model) takes the period from the answer it follows
        tool, args, _near = T.route(ctx, f"Compare {name} with last year", why.focus)
        assert tool == "compare" and args.get("a") == week, args
        cmp = tools.call(ctx, "compare", {"metric": key, "a": week}, actor="t")
        assert "week of 12 Oct" in cmp.title, cmp.title
        # the model's month for it is that week (it compared the week of 28 Sep, holding 1 Oct)
        assert T.keep_period({"metric": key, "a": "2026-10"}, why.focus)["a"] == week
        s.rollback()


def test_a_month_means_the_latest_period_that_starts_in_it(night):  # noqa: F811
    """#269 (0.45): "2026-10" for a weekly number is the latest stored week that starts in
    October (the model's month gave the week of 28 Sep, holding 1 Oct: "the last two weeks" was
    answered for late September); a full date is still the period holding it; a monthly number
    is unchanged."""
    import datetime as dt
    from decimal import Decimal

    from othor.tools.answers import pick_period

    weeks = {dt.date(2026, 9, 28) + dt.timedelta(weeks=i): Decimal(i) for i in range(5)}
    assert pick_period(weeks, "2026-10") == dt.date(2026, 10, 26)
    assert pick_period(weeks, "2026-09") == dt.date(2026, 9, 28)
    assert pick_period(weeks, "2026-10-01") == dt.date(2026, 9, 28)  # a date: the week holding it
    assert pick_period(weeks, "2026-11") == dt.date(2026, 10, 26)  # none starts in it: as before
    days = {dt.date(2026, 10, 1) + dt.timedelta(days=i): Decimal(i) for i in range(31)}
    assert pick_period(days, "2026-10") == dt.date(2026, 10, 31)
    months = {dt.date(2026, m, 1): Decimal(m) for m in (8, 9, 10)}
    assert pick_period(months, "2026-09") == dt.date(2026, 9, 1)

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        key, _name = _weekly_days(s, svc, cid)
        latest = tools.call(ctx, "why_changed", {"metric": key}, actor="t")
        october = tools.call(ctx, "why_changed", {"metric": key, "period": "2026-10"}, actor="t")
        s.rollback()
    assert "28 Sep" not in october.title
    assert october.focus["period"] == latest.focus["period"]  # the latest week, in October


def test_last_year_is_the_same_period_a_year_back() -> None:
    """#272 (0.45): the same week 52 weeks back (same weekday), the same day, the same month."""
    import datetime as dt

    from othor.tools.answers import last_year, when_of

    assert last_year("week", dt.date(2026, 10, 19)) == dt.date(2025, 10, 20)
    assert last_year("day", dt.date(2026, 10, 19)) == dt.date(2025, 10, 19)
    assert last_year("month", dt.date(2026, 10, 1)) == dt.date(2025, 10, 1)
    assert last_year("day", dt.date(2028, 2, 29)) is None  # no 29 Feb a year back
    # a period in another year than the one it is set against names its year
    assert when_of("week", dt.date(2025, 10, 20), dt.date(2026, 10, 19)) == "week of 20 Oct 2025"
    assert when_of("week", dt.date(2026, 10, 12), dt.date(2026, 10, 19)) == "week of 12 Oct"


def test_compare_with_last_year_never_falls_back_to_another_period(night):  # noqa: F811
    """#272 (0.45): "Compare … with last year" is the same week last year or a plain line that it
    isn't stored; never the week after it or the week before this one (the follow-up compared the
    week of 19 Oct with the week of 27 Oct 2025, shown without its year)."""
    import datetime as dt

    from othor.tools import answers as A
    from othor.tools.read import _rd

    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        ctx = _ctx(s, svc, cid)
        rd = _rd(ctx)
        e = A._entry(rd, "collections")
        tot = A.series(
            A._points(rd, "collections"), "collections", "week", e, run_date=rd.run.run_date
        )
        week, ly = dt.date(2026, 10, 19), dt.date(2025, 10, 20)
        for args in ({"a": "2026-10-19"}, {"a": "2026-10-19", "b": "2025-10"}):
            got = tools.call(ctx, "compare", {"metric": "collections", **args}, actor="t")
            if ly in tot:
                assert got.data["b"] == ly.isoformat(), got.data
                assert "week of 20 Oct 2025" in got.title, got.title
            else:
                assert got.empty == "Last year's week of 20 Oct 2025 isn't in your data yet.", got
                assert "b" not in (got.data or {})
            assert got.focus.get("period") == week.isoformat()
        # another period asked for by name is still compared as asked
        prev = tools.call(
            ctx,
            "compare",
            {"metric": "collections", "a": "2026-10-19", "b": "2026-10-12"},
            actor="t",
        )
        assert prev.data["b"] == "2026-10-12"
        s.rollback()
