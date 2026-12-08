# SPDX-License-Identifier: Apache-2.0
"""The finding panel review (owner, 7 Dec 2026): six tabs with Details, the panel alone for a
panel request, a held finding says so and stays open, the Query tab's parameters, no run number
or database name in plain copy, and one answer for a finding outside a member's part."""

from __future__ import annotations

import re

from othor.web import member
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import _fp, _post, night  # noqa: F401

ALONE = {"X-Othor-Panel": "overlay"}


def _run(env, h) -> int:  # type: ignore[no-untyped-def]
    page = env.client.get(h + "/sweep").text
    return int(re.search(r"/sweep/finding/\w+\?run=(\d+)", page).group(1))


def test_six_tabs_details_holds_the_record_tabs(night):  # noqa: F811
    env, h, cid, rid, svc = night
    fp = _fp(svc, cid, rid, "net_hiding_gross")
    page = env.client.get(h + f"/sweep/finding/{fp}").text
    tabs = re.findall(r'class="tab[^"]*"[^>]*>([^<]+)<', page.split('class="pane-tabs')[1])[:8]
    assert "Details" in tabs and len(tabs) <= 6
    for gone in ("How it’s calculated", "Query", "Run"):
        assert gone not in tabs
    det = env.client.get(h + f"/sweep/finding/{fp}?tab=sql").text
    assert 'class="detail-switch' in det
    for k in ("How it’s calculated", "The number", "Query", "Run"):
        assert k in det.split('class="detail-switch')[1][:1500], k
    # the Query tab: its note once, its parameters with their values
    assert det.count("Read-only") <= 1 and ">Parameters<" in det
    # no run number in plain copy: the subtitle says the night, the foot the run in words
    assert "Sweep · Sun 1 Nov" in page and "Last night’s run" in page
    assert not re.search(r">[^<]*Run #\d{4}[^<]*</(h2|p|span)>", page.split("run-chip")[0])


def test_a_panel_request_gets_the_panel_alone(night):  # noqa: F811
    env, h, cid, rid, svc = night
    fp = _fp(svc, cid, rid, "net_hiding_gross")
    whole = env.client.get(h + f"/sweep/finding/{fp}?tab=why")
    alone = env.client.get(h + f"/sweep/finding/{fp}?tab=why", headers=ALONE)
    assert alone.status_code == 200 and 'id="overlay"' in alone.text
    assert 'role="dialog"' in alone.text and 'aria-modal="true"' in alone.text
    assert 'id="main"' not in alone.text and len(alone.content) < len(whole.content) / 2
    assert len(alone.content) < 15 * 1024


def test_a_snoozed_finding_says_so_and_its_panel_stays_open(night):  # noqa: F811
    env, h, cid, rid, svc = night
    fp = _fp(svc, cid, rid, "missing_records")
    run = _run(env, h)
    here = f"/sweep/finding/{fp}?run={run}"
    r = _post(env, h, f"/sweep/finding/{fp}/snooze?run={run}&panel={here}")
    assert r.status_code == 303 and r.headers["location"] == here
    page = env.client.get(h + here).text
    assert "Snoozed until 8 Nov" in page and "Undo snooze" in page
    foot = page.split("panel-foot-actions")[1][:3000]
    assert ">Snooze<" not in foot and ">Mute<" not in foot
    # a held finding opens from Sweep's Suppressed tab
    assert f'href="/sweep/finding/{fp}?run=' in env.client.get(h + "/sweep?tab=suppressed").text
    # a panel address from elsewhere is never followed
    bad = _post(env, h, f"/sweep/finding/{fp}/undo?run={run}&panel=https://example.com/")
    assert "example.com" not in bad.headers.get("location", "")


def test_one_answer_for_a_finding_outside_a_members_part() -> None:
    # never the other part's name (the member scope guard): the kind of part it is
    body = {"metric": "net_revenue", "breakdown": "region", "slots": {"fall": {"name": "South"}}}
    view = {"areas": ["Sales"], "only": {"region": ["North"]}}
    assert member.about_finding(body, {}, view) == (
        "This finding is about another region. You cover Sales in North."
    )
    assert "South" not in member.about_finding(body, {}, view)
    assert member.about_finding({"metric": "x"}, {}, {"areas": ["Finance"]}) == (
        "This finding is outside what you cover. You cover Finance."
    )
