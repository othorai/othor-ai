# SPDX-License-Identifier: Apache-2.0
"""The sample company's next weeks on real nights (docs/plans/sample-demo-events.md).

The nights from 20 Nov 2026 (three before the events start on 23 Nov; by default to
2 Jan 2027; OTHOR_EVENT_NIGHTS=103 runs to 2 Mar, the daily 100-night brief test's window),
the sources loaded as of each night from the generator with its events
(tests/fixtures/sample_company/events.py), read and run the real way, as
tests/e2e/test_nights.py does for Oct. The owner's answers are given up front (Skarfab's pause,
the Surat shutdown) and the 5e watches are on, as production's Indigo Thread has them.

Each morning's Leadership issue and its email subject are kept (OTHOR_EVENTS_SUMMARY=<path>
writes them as JSON), and each event is checked on the night it should show: the tag, the
detector, a finding cleared by the data, the subject line. Needs `make dev`.

`OTHOR_SAMPLE_STREAM=demo` runs the live demo company's stream instead
(tests/fixtures/sample_company/demo_stream.py, docs/plans/live-demo-account.md): its first run
on 20 Nov reads the two databases only (no MIS sheet, no earlier snapshots, as a company set up
that day), its nights run from 21 Nov (30 by default; OTHOR_EVENT_NIGHTS=131 runs to 31 Mar),
and the richness test checks every morning against the plan's target. The shared stream's event
checks are skipped then.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from othor.engine import orchestrator
from othor.engine.replay import replay
from othor.engine.store import RunFiles, read_json
from tests.fixtures.sample_company import e2e
from tests.fixtures.sample_company.history import prior_snapshots
from tests.integration.run_world import confirm_sample, engine_ctx, require_sources
from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN

D = dt.date
DEMO = e2e.DEMO
# shared: three nights before the seam, so 23 Nov isn't all New; demo: the night after setup
FIRST = D(2026, 11, 21) if DEMO else D(2026, 11, 20)
# shared: 20 Nov – 2 Jan (103: to 2 Mar); demo: 21 Nov – 20 Dec (131: to 31 Mar)
COUNT = int(os.environ.get("OTHOR_EVENT_NIGHTS", "30" if DEMO else "44"))
NIGHTS = [FIRST + dt.timedelta(days=i) for i in range(COUNT)]


def _clock(night: dt.date):
    at = dt.datetime.combine(night - dt.timedelta(days=1), dt.time(20, 35), tzinfo=dt.UTC)
    return lambda: at


def _out(ctx, cid, rid, name):
    return read_json(RunFiles(ctx.settings.runs_dir(cid), rid).outputs / name)


@pytest.fixture(scope="module")
def nights(tmp_path_factory):
    from othor.core.db import make_engine, make_session_factory
    from othor.core.tenancy import system_scope
    from othor.migrations.runner import upgrade

    require_sources()
    tmp = tmp_path_factory.mktemp("events")
    url = f"sqlite:///{tmp / 'meta.db'}"
    upgrade(url)
    sf = make_session_factory(make_engine(url))
    with sf() as s, system_scope("e2e"):
        co = Company(slug="indigothread", name="Indigo Thread Co.")
        s.add(co)
        s.commit()
        cid = co.id
    erp_url, dw_url = e2e.ensure_databases(ERP_ADMIN, DW_ADMIN)
    first = FIRST - dt.timedelta(days=1)
    ctx = engine_ctx(sf, tmp, clock=_clock(first))
    c = e2e.as_of(first)
    e2e.load_night(c, erp_url, dw_url, ctx.settings.sample_dir / "sheets")
    confirm_sample(ctx, cid, c, with_mis=not DEMO, e2e=True, watches=True, surat_answered=True)
    with ctx.sf() as s, tenant_scope(cid):
        company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        f = orchestrator.start_fixture(
            ctx,
            s,
            company,
            run_date=first,
            points={} if DEMO else {"erp_db": prior_snapshots(c, FIRST)},
            image_version="0.1.0",
        )
        s.commit()
        fid = f.id
    with tenant_scope(cid):
        assert orchestrator.execute(ctx, fid) == "done"
    runs = {first: fid}
    log: dict[dt.date, dict[str, Any]] = {}
    for night in NIGHTS:
        ctx = engine_ctx(sf, tmp, clock=_clock(night))
        e2e.load_night(e2e.as_of(night), erp_url, dw_url, ctx.settings.sample_dir / "sheets")
        with ctx.sf() as s, tenant_scope(cid):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            r = orchestrator.start(
                s, company, kind="nightly", run_date=night, now=ctx.clock(), image_version="0.1.0"
            )
            s.commit()
            rid = r.id
        with tenant_scope(cid):
            assert orchestrator.execute(ctx, rid) == "done", night
        runs[night] = rid
        log[night] = morning(ctx, cid, rid, night)
    path = os.environ.get("OTHOR_EVENTS_SUMMARY")
    if path:
        Path(path).write_text(
            json.dumps({d.isoformat(): v for d, v in log.items()}, indent=1, ensure_ascii=False)
        )
    return ctx, cid, runs, log


def morning(ctx, cid, rid, night: dt.date) -> dict[str, Any]:
    """The Leadership issue of the night, its email subject, and the night's finding changes."""
    from othor.briefs.models import Brief, BriefIssue
    from othor.mail.delivery import brief_mail
    from othor.mail.messages import brief_subject

    with ctx.sf() as s, tenant_scope(cid):
        company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        brief = s.scalars(sa.select(Brief).where(Brief.name == "Leadership")).one()
        issue = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == brief.id, BriefIssue.run_id == rid)
        ).one()
        subject = brief_subject(brief_mail(s, company, brief, issue))
        body = dict(issue.body)
    found = _out(ctx, cid, rid, "findings.json")
    return {
        "title": issue.title,
        "subject": subject,
        "quiet": bool(body.get("quiet")),
        "since": body.get("since") or {},
        "items": [
            {"title": i.get("title"), "change": i.get("change"), "detector": i.get("detector")}
            for i in body.get("items") or []
        ],
        "still_open": [x.get("title") for x in body.get("still_open") or []],
        # 0.28.5: "Since last week"
        "week": {
            "line": (body.get("week") or {}).get("line"),
            "fixed": [(x["title"], x["how"]) for x in (body.get("week") or {}).get("fixed") or []],
        },
        "changes": [
            {
                "detector": f["detector"],
                "metric": f.get("metric"),
                "change": f.get("change"),
                "status": f["status"],
                "title": (f.get("text") or {}).get("title", ""),
                "reason": (f.get("resolved") or {}).get("reason"),
            }
            for f in found
            if f.get("change") in ("New", "Worse", "Better", "Came back", "Resolved")
        ],
    }


shared_only = pytest.mark.skipif(DEMO, reason="the shared stream's events")
demo_only = pytest.mark.skipif(not DEMO, reason="the live demo stream")


def richness(log: dict[dt.date, dict[str, Any]]) -> dict[str, Any]:
    """The demo stream's richness: the share of mornings where Leadership has 4+ items, the
    share with a New/Worse/Better/Resolved line, and any empty morning that isn't a planned quiet
    one. The plan's target was 85% and 70% (20 Nov 2026, met then: 90% and 77%)."""
    from tests.fixtures.sample_company.demo_stream import QUIET_MORNINGS

    n = len(log)
    rich = [d for d, m in log.items() if len(m["items"]) >= 4]
    line = [
        d
        for d, m in log.items()
        if any(m["since"].get(k) for k in ("new", "worse", "better", "resolved"))
    ]
    empty = [d for d, m in log.items() if not m["items"] and d not in QUIET_MORNINGS]
    return {
        "mornings": n,
        "rich": len(rich) / n,
        "line": len(line) / n,
        "empty": empty,
    }


def _changes(log, day: dt.date, detector: str, change: str) -> list[dict[str, Any]]:
    return [x for x in log[day]["changes"] if x["detector"] == detector and x["change"] == change]


def _between(log, lo: dt.date, hi: dt.date, detector: str, change: str) -> list[dt.date]:
    return [d for d in sorted(log) if lo <= d <= hi and _changes(log, d, detector, change)]


def test_every_night_has_a_leadership_issue_and_a_dated_subject(nights):
    _ctx, _cid, _runs, log = nights
    for night, m in log.items():
        assert m["subject"].endswith(f"{night.day} {night:%b}"), (night, m["subject"])
        assert " · Leadership · " in m["subject"]


@shared_only
def test_e1_ravira_back_clears_its_silence(nights):
    """Ravira's invoice of 24 Nov is in the data of 25 Nov: its silence is cleared by data."""
    _ctx, _cid, _runs, log = nights
    got = _between(log, D(2026, 11, 25), D(2026, 11, 27), "missing_records", "Resolved")
    assert got, [log[d]["changes"] for d in (D(2026, 11, 25), D(2026, 11, 26))]


@shared_only
def test_south_is_cleared_once_november_is_in(nights):
    """P1 compares September and October; with November complete it is cleared by data."""
    _ctx, _cid, _runs, log = nights
    assert _changes(log, D(2026, 12, 1), "net_hiding_gross", "Resolved")


@shared_only
def test_e3_the_clean_up_shows_as_better(nights):
    """Six silent customers marked inactive on 1 Dec: the 90-day count is Better on 2 Dec."""
    _ctx, _cid, _runs, log = nights
    (got,) = _changes(log, D(2026, 12, 2), "missing_records", "Better")
    assert got["title"].startswith("10 customers")


@shared_only
def test_e6_receivables_over_60_days_get_worse(nights):
    """E6 (spec changed 3 Dec 2026, owner; back in 0.45, #250): the late payers' rise is gradual
    from 24 Nov and the ₹ over 60 days carries over week to week, so up to the week of 14 Dec it
    stays inside its forecast band and a step can't be tested yet (changepoint 7 needs 4 weeks
    after). The run of 28 Dec reads the week of 21 Dec above its forecast (New, or Worse on the
    item already open for it): the quarter-end push names the numbers orders drive, never money
    owed, and one day of its dates no longer covers a week."""
    _ctx, _cid, _runs, log = nights
    got = [
        x
        for change in ("New", "Worse")
        for x in _changes(log, D(2026, 12, 28), "forecast_breach", change)
        if "over 60 days" in x["title"]
    ]
    assert got, log[D(2026, 12, 28)]["changes"]
    early = [
        (d, x["title"])
        for d in sorted(log)
        if D(2026, 12, 9) <= d < D(2026, 12, 28)
        for x in log[d]["changes"]
        if "over 60 days" in x["title"] and x["change"] in ("New", "Worse")
    ]
    assert early == [], early


@shared_only
def test_e8_a_calm_week_and_e10_the_year_end_push_are_quiet(nights):
    """Mid-December nothing new or worse for a week, and the year-end invoicing push (the
    quarter-end known pattern) isn't a finding: those mornings lead with what's still open.
    (0.28.5: an item now stays a week after its last change, as 0.28.4 meant; before, items
    left early, counted from the day Sweep first saw them, and these mornings read Quiet day.)"""
    _ctx, _cid, _runs, log = nights
    calm = [D(2026, 12, d) for d in (15, 16, 17, 18, 19, 20, 28, 29, 30, 31)]
    for d in calm:
        # 28 Dec: E6's receivables over 60 days opens (#250, 0.45); nothing else moves
        moved = [
            i
            for i in log[d]["items"]
            if str(i["change"]).startswith(("New", "Worse")) and "over 60 days" not in i["title"]
        ]
        assert not moved, (d, moved)
        if d != D(2026, 12, 28):
            assert log[d]["subject"].startswith(("Still open", "Quiet day")), (d, log[d]["subject"])
    for d in calm[6:]:  # the year-end push: no revenue finding opens for it (E6 is money owed)
        got = _changes(log, d, "forecast_breach", "New")
        assert not [x for x in got if x["metric"] != "receivables_over_60"], d
    # an item leaves the top items a week after its last change (25 Dec: Better)
    assert any("customers" in str(i["title"]) for i in log[D(2026, 12, 31)]["items"])
    assert not any("customers" in str(i["title"]) for i in log[D(2027, 1, 2)]["items"])


@shared_only
def test_not_every_morning_says_still_open(nights):
    """The point of the events: the subject leads with what changed on enough mornings."""
    _ctx, _cid, _runs, log = nights
    fresh = [d for d, m in log.items() if not m["subject"].startswith("Still open")]
    assert len(fresh) >= len(log) // 5, [(d, log[d]["subject"]) for d in sorted(log)]


@shared_only
def test_since_last_week_says_what_got_fixed_and_how(nights):
    """0.28.5: Ravira's silence, cleared on 25 Nov, is under Fixed ("Back to normal on 25 Nov")
    for the week after; the calm mid-December mornings still carry the week's line; a week with
    nothing reported, fixed or open has no section."""
    _ctx, _cid, _runs, log = nights
    fixed = log[D(2026, 11, 26)]["week"]["fixed"]
    assert any("Ravira" in t and how.startswith("Back to normal on 2") for t, how in fixed), fixed
    assert not any("Ravira" in t for t, _h in log[D(2026, 12, 10)]["week"]["fixed"])
    for d in (D(2026, 12, 16), D(2026, 12, 18)):
        line = log[d]["week"]["line"] or ""
        assert line.startswith("Last 7 days: "), (d, line)


def test_every_night_replays(nights):
    ctx, cid, runs, _log = nights
    with tenant_scope(cid):
        for night, rid in sorted(runs.items()):
            assert replay(ctx, rid).ok, night


# The bars since 0.49.2 (5 Dec 2026): two corrections to Sweep took the stream below the plan's
# 85% and 70%, each for the right reason, so the bars follow them rather than the other way:
# - rising variance 2 (264bf041, 25 Nov): the Coimbatore and Surat dispatch spreads, planted from
#   October, are found on the first night (21 Nov) instead of only on 26 Nov; from 28 Nov they
#   sit in "Still open", so four mornings (29 Nov - 1 Dec, 16 Dec) have three changed items and
#   26 Nov has no change line (90% -> 80%, 77% -> 70%);
# - changepoint 7 (f3d3d317, 0.44, #238): the cash balance and receivables-over-60 steps were
#   carry-over in a stock, the false alarms #238 cut; from 0.47 the cost of goods step of 16 Nov
#   is gone too, and with them the change lines of 7 and 14 Dec (70% -> 67%).
# Richer mornings again need the stream's calendar (demo_stream), not looser detectors.
RICH, LINE = 0.80, 0.65


@demo_only
def test_the_demo_mornings_are_rich(nights):
    _ctx, _cid, _runs, log = nights
    got = richness(log)
    assert got["rich"] >= RICH and got["line"] >= LINE and not got["empty"], got
