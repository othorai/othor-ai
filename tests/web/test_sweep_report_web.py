# SPDX-License-Identifier: Apache-2.0
"""Sweep by brief and the Detailed Sweep report (0.61.0, the owner's previews G3h and J1 of 20 Dec
2026) on the sample's 1 Nov night: the findings grouped as the night's facts place them, each
with its chart; "Also found" last and open; the Detectors table in Running and Not running with
each check's count today; the report's stages add up to the night's tests, its funnel drawn from
a ChartSpec, its tables with each test's p value and q value. Needs `make dev && make seed`."""

from __future__ import annotations

import html
import re
from decimal import Decimal

import sqlalchemy as sa

from othor import figures, night_facts
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.engine import sweep_funnel
from othor.engine.models import Run
from othor.web import sweep_report as srp
from othor.web import sweep_view as sv
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _load(svc, cid, rid):  # type: ignore[no-untyped-def]
    s = svc.sf()
    run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
    rv = sv.load(s, svc.settings, run, run.run_date)
    assert rv is not None
    return s, run, rv


def test_findings_are_grouped_by_brief_from_the_nights_facts(night):  # noqa: F811
    env, h, cid, rid, svc = night
    page = env.client.get(h + "/sweep").text
    with tenant_scope(cid):
        s, run, rv = _load(svc, cid, rid)
        with s:
            rec = night_facts.for_run(s, svc.settings, run)
            rows = sv.finding_rows(rv, s)
            also = sv.also_found(rv)
            g = srp.brief_groups(rv, s, svc.settings, rows, also)
            issues = {
                str(i.brief_id): i.body
                for i in s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == run.id))
            }
    lead_bid = rec["night"]["lead_brief"]
    lead = rec["briefs"][lead_bid]
    first = g["groups"][0]
    assert first["title"] == f"In the {srp.brief_name(lead['name'])}"
    # the brief's own order, lead first: the facts' items, never ranked again
    assert [c["fp"] for c in first["rows"]][: len(lead["items"])] == lead["items"]
    # a finding the brief lists under "Also worth a look" sits last in its group, labelled
    worth = [
        i["fingerprint"] for i in issues[lead_bid].get("also_items") or [] if i["kind"] == "confirm"
    ]
    assert [c["fp"] for c in first["worth"]] == [
        fp for fp in worth if fp in {c["fp"] for c in rows}
    ]
    # every open finding in one group only, and the groups' counts add up to the open findings
    placed = [c["fp"] for x in g["groups"] for c in x["rows"] + x["worth"]]
    assert sorted(placed) == sorted(c["fp"] for c in rows) and len(set(placed)) == len(placed)
    assert sum(x["n"] for x in g["groups"]) == len(figures.open_findings(rv.shown))
    if any(x["title"] == "Not in a brief" for x in g["groups"]):
        assert g["groups"][-1]["title"] == "Not in a brief"
    # the page: each group's heading with its count, no brief chip inside a group
    for x in g["groups"]:
        assert f"{html.escape(x['title'], quote=False)} · {x['n']}" in html.unescape(page) or (
            f"{x['title']} · {x['n']}" in html.unescape(page)
        )
    assert "In Leadership brief</span>" not in page
    # "Also found" is the last group, open (not folded away), with its line
    assert page.index('id="also-found"') > page.index('id="sg-1"')
    assert '<details class="also-found"' not in page
    assert "Worth knowing, with no money at stake" in page
    # the words (i) is in the tutorial now; no tiles row, no three numbers
    for gone in (
        "What the words on each finding mean",
        "Metrics with enough history",
        "Tests today",
        "det-sq",
    ):
        assert gone not in page, gone
    # the Detailed Sweep report from the title row
    assert f'href="/sweep/report?run={run.number}" id="det-report-btn"' in page
    assert ">Detailed Sweep report</a>" in page


def test_each_finding_shows_its_chart_in_the_white_space(night):  # noqa: F811
    env, h, cid, rid, svc = night
    page = env.client.get(h + "/sweep").text
    with tenant_scope(cid):
        s, _run, rv = _load(svc, cid, rid)
        with s:
            rows = sv.finding_rows(rv, s)
    with_chart = [c for c in rows if c["chart"] is not None]
    assert with_chart, "the sample night's findings have charts"
    for c in rows:
        art = re.search(
            rf'<article class="finding-row ws" id="f-{c["fp"]}">(.*?)</article>', page, re.S
        )
        assert art, c["title"]
        body = art.group(1)
        assert ('class="ws-chart"' in body) == (c["chart"] is not None), c["title"]
        if c["money"]:  # the finding's own money words, under its text
            assert (
                f'<span class="finding-money">{html.escape(c["money"], quote=False)}</span>' in body
            )


def test_detectors_in_running_and_not_running_with_todays_count(night):  # noqa: F811
    env, h, cid, rid, svc = night
    page = env.client.get(h + "/sweep").text
    with tenant_scope(cid):
        s, _run, rv = _load(svc, cid, rid)
        with s:
            also = sv.also_found(rv)
            dg = srp.detector_groups(rv, sv.detector_rows(rv, s), also)
    got = figures.found_by_check(rv.shown, also)
    assert dg["running"] and dg["off"]
    assert f"Running · {len(dg['running'])}" in page and f"Not running · {len(dg['off'])}" in page
    for r in dg["running"]:
        n = got.get(r["key"], {"findings": 0, "also": 0})
        want = (
            f"{n['findings']} finding{'s' if n['findings'] != 1 else ''}"
            if n["findings"]
            else f"{n['also']} also found"
            if n["also"]
            else "Nothing today"
        )
        assert r["today"] == want, r["key"]
        row = re.search(rf'<tr class="[a-z]+" id="det-{r["key"]}">(.*?)</tr>', page, re.S)
        assert row and want in row.group(1), r["key"]
        assert f'#det-{r["key"].replace("_", "-")}"' in row.group(1)  # its icon from the sprite
    for r in dg["off"]:
        assert r["status"] in ("Could not run", "Not on")
    lag = next(r for r in dg["off"] if r["key"] == "lead_lag")
    assert lag["missing"] == "Needs two numbers that move together"
    assert "Answer 1 question →</a>" in page.split('id="det-lead_lag"', 1)[1].split("</tr>", 1)[0]
    total = len(dg["running"]) + len(dg["off"])
    assert f'Detectors <span class="hint count">· {total}</span>' in page


def test_the_report_stages_add_up_to_the_nights_tests(night):  # noqa: F811
    _env, _h, cid, rid, svc = night
    with tenant_scope(cid):
        s, run, rv = _load(svc, cid, rid)
        with s:
            r = srp.report(rv, s, svc.settings)
            rec = night_facts.for_run(s, svc.settings, run)
    c = r["counts"]
    assert r["check"] and c["tested"] == figures.tests_run(rv.doc)
    assert sum(c[k] for k in sweep_funnel.STAGES) == c["tested"]
    assert c["weighed"] == c["together"]  # q weighed every test but the goals'
    assert c["tested"] + c["untested"] == len(rv.results)
    assert c["found"] == len(rec["findings"])
    # every "no signal" test's p is not under the raw bar (the gate's first step)
    from othor.engine import detect

    for x in sweep_funnel.split(rv.results)["nosig"]:
        pool = detect.pool_of(
            type("R", (), {"detector": x["detector"], "version": str(x["version"])})()
        )  # type: ignore[arg-type]
        bar = detect.RAW_P if pool.raw_p is None else pool.raw_p
        assert Decimal(x["p_value"]) >= bar or pool.raw_p is not None
    steps = r["funnel"]["steps"]
    assert [x["n"] for x in steps] == sorted((x["n"] for x in steps), reverse=True)
    assert steps[0]["n"] == c["tested"] and steps[6]["n"] == c["findings"]


def test_the_report_page(night):  # noqa: F811
    env, h, cid, rid, svc = night
    with tenant_scope(cid):
        s, run, rv = _load(svc, cid, rid)
        with s:
            r = srp.report(rv, s, svc.settings)
    resp = env.client.get(h + f"/sweep/report?run={run.number}")
    assert resp.status_code == 200
    page = html.unescape(resp.text)
    c = r["counts"]
    assert "<h1>Detailed Sweep report</h1>" in page
    assert re.search(
        rf"{c['tested']:,} tests on \d+ numbers · \d+ detectors \(\d+ ran\) · run ", page
    )
    assert "Detailed report</span>" in page and "← Back to Sweep" in page
    # the funnel: one SVG step per stage, drawn from the funnel ChartSpec
    assert page.count('data-chart="sweep-funnel-') == len(r["funnel"]["steps"])
    assert "Widths on a log scale, so the small steps stay readable." in page
    assert f"testing all {c['together']:,} at once" in page
    # every stage that holds tests has its table; the p and q (i) say what they are
    for sec in r["sections"]:
        assert f'id="sec-{sec["id"]}"' in page
        if len(sec["rows"]) > 10:
            assert f"Show all {len(sec['rows']):,}" in page
    assert srp.P_TEXT in page and "false discovery rate, Benjamini–Hochberg" in page
    assert "p value" in page and "q value" in page
    # the exact value on hover; one under a millionth says so
    tiny = [x for sec in r["sections"] for x in sec["rows"] if x["p_exact"].startswith("p <")]
    for x in tiny:
        assert x["p_exact"] == "p < 0.000001"
    assert 'title="p = ' in page
    # an old run that isn't there
    assert env.client.get(h + "/sweep/report?run=9999").status_code == 404
    # the plain-words rule: no detector key or reason code on the page
    for raw in ("not significant after FDR", "below materiality", "also seen as", "changepoint ("):
        assert raw not in page, raw


def test_in_a_brief_shows_its_parts(night):  # noqa: F811
    """The demo review (owner, 21 Dec 2026): Home's cards count only a brief's items, the report's
    "In a brief" also the "Also still open" list, so the step says its parts, both from the
    night's facts: "In a brief · 2 needing you, 6 still open"."""
    _env, _h, cid, rid, svc = night
    with tenant_scope(cid):
        s, run, rv = _load(svc, cid, rid)
        with s:
            r = srp.report(rv, s, svc.settings)
            rec = night_facts.for_run(s, svc.settings, run)
    facts = night_facts.by_fingerprint(rec)
    found = [fp for fp, x in facts.items() if x.get("briefs")]
    needing, still = night_facts.brief_parts(facts, found)
    assert set(needing) | set(still) == set(found) and not set(needing) & set(still)
    for fp in needing:  # an item of some brief
        assert any("item" in p for p in facts[fp]["briefs"].values())
    step = next((x for x in r["funnel"]["steps"] if x["key"] == "brief"), None)
    if step is None:
        return
    assert step["n"] == len(needing) + len(still)
    if still:
        assert step["sub"] == f"{len(needing):,} needing you, {len(still):,} still open"
    else:
        assert step["sub"] == ""


def test_brief_parts_reads_the_places() -> None:
    facts = {
        "a": {"briefs": {"1": {"item": 1}}},
        "b": {"briefs": {"1": {"still_open": True}, "2": {"item": 3}}},
        "c": {"briefs": {"1": {"still_open": True}}},
        "d": {},
    }
    assert night_facts.brief_parts(facts, ["a", "b", "c", "d"]) == (["a", "b"], ["c"])
