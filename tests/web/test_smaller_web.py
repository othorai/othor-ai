# SPDX-License-Identifier: Apache-2.0
"""Sweep › Smaller changes (0.42, owner 25 Nov 2026) on the steady-state night: the page from
Sweep's ⋯ menu lists what the night's stored results say cleared the bar but was stopped by the
money floor, never as a finding; chips, Mute and Undo, Watch and Link to money happen in place.
Needs `make dev && make seed`.

From 0.44 (changepoint 7, #238) the steady night has no step under the floor: the steps in a part
that version 6 found there (a bank line's cash, a region's receivables) carry over week to week
and are under the bar. The page reads a run's stored results whatever version made them, so these
tests read the same night sealed with changepoint 6, as a run made by 0.43 replays."""

from __future__ import annotations

import datetime as dt
import html
import re

import pytest
import sqlalchemy as sa

from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding, Mute, Run, Watch
from othor.ontology import service as ontology
from othor.web import smaller_view as smv
from othor.web import sweep_view as sv
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import _post, night6  # noqa: F401


@pytest.fixture
def night(night6):  # noqa: F811
    return night6


def _picked(svc, cid, rid):  # type: ignore[no-untyped-def]
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        rv = sv.load(s, svc.settings, run, dt.date(2026, 11, 1))
        assert rv is not None
        return rv, smv.select(rv.results, rv.compiled, today=rv.today)


def _rows(page: str) -> list[str]:
    return re.findall(r'<li class="smaller-row" data-row="([0-9a-f]+)"', page)


def test_the_page_lists_what_the_floor_held_back_never_as_a_finding(night):
    env, h, cid, rid, svc = night
    rv, picked = _picked(svc, cid, rid)
    kinds = {p["kind"] for p in picked}
    assert kinds == {"nomoney", "floor", "good"}, "the steady night has all three kinds"
    with svc.sf() as s, tenant_scope(cid):
        found = set(s.scalars(sa.select(Finding.fingerprint).where(Finding.run_id == rid)))
    assert not {p["finding"]["fingerprint"] for p in picked} & found  # never a finding
    page = html.unescape(env.client.get(h + "/sweep/smaller").text)
    assert "<h1>Smaller changes</h1>" in page
    assert "They aren’t in your briefs, so the briefs stay short" in page
    assert _rows(page) == [p["finding"]["fingerprint"] for p in picked]
    for p in picked:
        assert p["finding"]["text"]["title"] in page
    # under the floor names its money and the floor; each row's small chart is an SVG
    floor = next(p for p in picked if p["kind"] == "floor")
    assert f"{smv.sweep_text.money(floor['money'])} at risk · under your ₹5 L floor" in page
    assert page.count('class="smaller-spark"') >= 1 and "<svg" in page
    # every row carries its provenance behind the (i): the run and the Business Model version
    assert page.count("How this was worked out") == len(picked)
    assert f"run #{rv.run.number:04d} of 1 Nov" in page
    assert "Problems worth reporting: over ₹5 L" in page and 'href="/ontology#floor-row"' in page
    # no run number in plain copy (Home review rule, 0.53): the foot says the night; the run is
    # behind each row's (i) only
    foot = page[page.index('class="smaller-foot"') :]
    assert "Night of 1 Nov · Problems worth reporting" in foot and "run #" not in foot[:300]
    sweep = env.client.get(h + "/sweep").text
    more = sweep[sweep.index('class="use top-more"') :]
    assert 'href="/sweep/smaller">Smaller changes<' in more[: more.index("</details>")]


def test_chips_filter_in_place_and_keep_the_choice_in_the_address(night):
    env, h, cid, rid, svc = night
    _rv, picked = _picked(svc, cid, rid)
    r = _post(env, h, "/sweep/smaller/show", {"value": "good"})
    assert r.status_code == 303 and r.headers["location"] == "/sweep/smaller?show=good"
    page = html.unescape(env.client.get(h + "/sweep/smaller?show=good").text)
    good = [p["finding"]["fingerprint"] for p in picked if p["kind"] == "good"]
    assert _rows(page) == good
    assert 'aria-pressed="true">Good news ' in page
    # a made-up choice is All
    r = _post(env, h, "/sweep/smaller/show", {"value": "<script>"})
    assert r.headers["location"] == "/sweep/smaller"


def test_mute_takes_a_row_out_and_undo_brings_it_back(night):
    env, h, cid, rid, svc = night
    _rv, picked = _picked(svc, cid, rid)
    fp = picked[0]["finding"]["fingerprint"]
    title = picked[0]["finding"]["text"]["title"]
    r = _post(env, h, f"/sweep/finding/{fp}/mute?back=smaller")
    assert r.status_code == 303 and r.headers["location"] == "/sweep/smaller"
    page = html.unescape(env.client.get(h + "/sweep/smaller").text)
    assert fp not in _rows(page) and "Muted · 1" in page and title in page
    with svc.sf() as s, tenant_scope(cid):
        m = s.scalars(sa.select(Mute).where(Mute.fingerprint == fp)).one()
        ev = s.scalars(sa.select(Event).where(Event.action == "finding.muted")).one()
        assert ev.after["from"] == "smaller" and m.ended_at is None
    r = _post(env, h, f"/sweep/finding/{fp}/undo?back=smaller")
    assert r.status_code == 303
    page = html.unescape(env.client.get(h + "/sweep/smaller").text)
    assert fp in _rows(page) and "Muted ·" not in page


def test_watch_opens_in_place_and_watches_the_part_that_moved(night):
    """A step in one part (a bank line, a plant) is watched in that part (0.42)."""
    env, h, cid, rid, svc = night
    rv, picked = _picked(svc, cid, rid)
    p = next(
        p for p in picked if p["finding"]["detector"] == "changepoint" and p["kind"] == "floor"
    )
    f = p["finding"]
    page = env.client.get(h + "/sweep/smaller").text
    href = f"/sweep/smaller?run={rv.run.number}&amp;panel=watch&amp;fp={f['fingerprint']}"
    assert href in page
    panel = html.unescape(env.client.get(h + html.unescape(href)).text)
    assert 'aria-label="Watch this"' in panel
    assert f"{f['breakdown_value']}, each week" in panel  # the part, not the total
    assert "<h1>Smaller changes</h1>" in panel  # over the page, not Sweep
    thr = re.search(r'name="threshold"[^>]*value="([^"]+)"', panel).group(1)
    r = _post(
        env,
        h,
        f"/sweep/watch/{f['fingerprint']}/start?run={rv.run.number}&back=smaller",
        {"threshold": thr},
    )
    assert r.status_code == 303 and r.headers["location"] == "/sweep/smaller"
    with svc.sf() as s, tenant_scope(cid):
        w = s.scalars(sa.select(Watch).where(Watch.created_from_finding == f["fingerprint"])).one()
        assert w.indicator["breakdown_value"] == f["breakdown_value"]


def test_link_to_money_applies_othor_ais_suggestion_as_a_new_version(night, monkeypatch):
    env, h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        recs = {r.key: r.body for r in ontology.active(s, ["metric"])}
        before = ontology.current_number(s)
    metric = next(
        k
        for k, b in sorted(recs.items())
        if b.get("unit") not in ("inr", None) and not b.get("at_stake") and not b.get("formula")
    )
    to = next(
        k
        for k, b in sorted(recs.items())
        if b.get("unit") == "inr" and b.get("kind", "flow") == "flow" and k != metric
    )
    # only what the page suggests is accepted
    r = _post(env, h, "/sweep/smaller/link", {"metric": metric, "to": to})
    assert r.status_code == 303
    with svc.sf() as s, tenant_scope(cid):
        assert ontology.current_number(s) == before
    monkeypatch.setattr(
        smv, "offered_links", lambda rv, s, today, m: {to} if m == metric else set()
    )
    r = _post(env, h, "/sweep/smaller/link?show=nomoney", {"metric": metric, "to": to})
    assert r.status_code == 303 and r.headers["location"] == "/sweep/smaller?show=nomoney"
    with svc.sf() as s, tenant_scope(cid):
        assert ontology.current_number(s) == before + 1
        rec = next(r for r in ontology.active(s, ["metric"]) if r.key == metric)
        assert rec.body["at_stake"] == {"metric": to}


def test_a_night_with_nothing_smaller_says_so(night, monkeypatch):
    env, h, _cid, _rid, _svc = night
    monkeypatch.setattr(smv, "select", lambda *a, **k: [])
    monkeypatch.setattr(smv, "_OUTSIDE", [])
    page = html.unescape(env.client.get(h + "/sweep/smaller").text)
    assert "No smaller changes" in page and "Everything real the night found is in Sweep" in page
    assert _rows(page) == []
