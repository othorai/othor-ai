# SPDX-License-Identifier: Apache-2.0
"""Home (3a, 3aa, 3b, 10k; M10a) on the steady-state night of Sun 1 Nov 2026.

The header and cards read the last run; the Sweep card's counts are Sweep's (one overlay);
proposals have Accept, Decline and Undo; questions are answered one at a time with Undo; a source
the run couldn't read and a recipient who left show as banners first; with nothing to review the
page is "All caught up". Every action writes an event; another company's id is a 404.
Needs `make dev && make seed`.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid

import sqlalchemy as sa

from othor.briefs.models import Recipient
from othor.core.events import record_event
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine.models import Proposal, Run, SeriesMeta
from othor.ontology import service
from othor.ontology.models import Question
from tests.web.conftest import Env
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _post(env: Env, h: str, path: str, data: dict | None = None):
    tok = env.csrf(h + "/home")
    return env.client.post(h + path, data={"csrf": tok, **(data or {})}, follow_redirects=False)


def _events(svc, cid, action):
    with svc.sf() as s, tenant_scope(cid):
        return s.scalars(sa.select(Event).where(Event.action == action)).all()


def test_the_page_reads_the_last_run_and_counts_agree_with_sweep(night):  # noqa: F811
    env, h, cid, rid, svc = night
    page = env.client.get(h + "/home").text
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        sw = run.summary["sweep"]
        version = service.current_number(s)
        open_q = s.scalar(
            sa.select(sa.func.count()).select_from(Question).where(Question.status == "open")
        )
    # design B2 (11 Nov 2026): the header line (Ontology version, run number) is gone; the
    # Sweep box's counts are Sweep's own. The weather's "How this was picked" names its run (v0.12).
    head = re.sub(r'<section class="weather .*?</section>', "", page, flags=re.S)
    assert f"Business Model v{version}" not in head and f"run #{run.number:04d}" not in head
    assert open_q and 'aria-label="Questions for you"' not in page  # #85: in the chat now
    assert "Leadership brief" in page and "Open brief →" in page
    box = page.split('aria-label="Sweep"', 1)[1]
    assert f'Sweep <span class="hint count">· {sw["findings"]} found</span>' in box
    # Home review #5: the link says how many more are on Sweep ("Open Sweep · 4 more →")
    assert re.search(r"Open Sweep( · \d+ more)? →", box)
    # #85: a table with the Data sources table's structure
    assert "<th>Finding</th>" in box and "Status" in box and "<th>Used in</th>" in box
    assert 'id="home-tag-terms"' in box  # #13: the exact terms behind the (i)


def test_a_goal_proposal_is_accepted_and_undone(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        p = s.scalars(sa.select(Proposal).where(Proposal.kind == "goal")).one()
        pid, n = str(p.id), service.current_number(s)
    # owner, 23 Nov 2026: the proposals moved from Home to the top of the Business Model page
    assert 'aria-label="Proposals"' not in env.client.get(h + "/home").text
    page = env.client.get(h + "/ontology").text
    assert 'aria-label="Proposals"' in page
    assert page.index('aria-label="Proposals"') < page.index("The business")
    assert "to review on Home" not in page
    # the one goal wording (0.48), in tonight's figures as every goal row shows them (the
    # proposal was made from the forecast of record: ₹57.2 Cr)
    assert "Net revenue FY27 · at today’s pace ₹56.7 Cr against the ₹60 Cr goal" in page
    assert "₹57.2 Cr" not in page.split('aria-label="Proposals"', 1)[1].split("</section>", 1)[0]
    assert "Morning Brief · forecast" in page
    assert f'action="/home/proposals/{pid}/accept?back=ontology"' in page
    # Accept and Suggest edits (owner, 23 Nov 2026): the chat opens on it; Decline went into it
    card = page.split('aria-label="Proposals"', 1)[1].split("</section>", 1)[0]
    assert f'href="/ontology?panel=othor&amp;subject=proposal:{pid}"' in card
    assert ">Suggest edits<" in card and ">Decline<" not in card
    # the row size, as Data sources' Tables · Schemas · Manage (owner, 23 Nov 2026)
    assert 'class="btn soft sm"' in card and 'class="btn sm" href="/ontology?panel=othor' in card
    r = _post(env, h, f"/home/proposals/{pid}/accept?back=ontology")
    assert r.status_code == 303
    assert r.headers["location"] == f"/ontology?decided={pid}&tab=review#proposals"
    page = env.client.get(h + r.headers["location"]).text
    assert (
        "Accepted · applies from tonight’s run" in page or "Accepted · applies from tonight" in page
    )
    with svc.sf() as s, tenant_scope(cid):
        assert service.current_number(s) == n + 1
        goal = next(x for x in service.active(s, ["goal"]) if x.key == "fy27_net_revenue")
        assert goal.body["at_risk_since"] == "2026-11-01"
    r = _post(env, h, f"/home/proposals/{pid}/undo")
    with svc.sf() as s, tenant_scope(cid):
        p = s.scalars(sa.select(Proposal).where(Proposal.id == uuid.UUID(pid))).one()
        assert p.status == "open" and service.current_number(s) == n + 2
    assert _events(svc, cid, "proposal.accepted") and _events(svc, cid, "proposal.undone")
    r = _post(env, h, f"/home/proposals/{pid}/decline?back=ontology")
    page = env.client.get(h + r.headers["location"]).text
    assert "Declined · it won’t be proposed again" in page


def test_the_same_goal_twice_is_one_proposal_decided_together(night):  # noqa: F811
    """indigodemo (23 Nov 2026): two goals on the same number, year and target each made an
    "at risk" proposal; the page shows the newest one, and its decision (and Undo) covers both."""
    env, h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        p = s.scalars(sa.select(Proposal).where(Proposal.kind == "goal")).one()
        twin = Proposal(
            company_id=cid,
            workspace_id=cid,
            kind="goal",
            text=p.text.split(" · ", 1)[0] + " · at today’s pace ₹57.1 Cr against the ₹60 Cr goal",
            evidence={**p.evidence},
            origin={**p.origin, "goal": "fy27_net_revenue_2"},
            fingerprint=p.fingerprint + ":twin",
            status="open",
            run_id=p.run_id,
        )
        s.add(twin)
        s.commit()
        pid, tid = str(p.id), str(twin.id)
    page = env.client.get(h + "/ontology").text
    card = page.split('aria-label="Proposals"', 1)[1]
    # one row for both, in tonight's figures (0.48: the stored ₹57.1 Cr isn't shown)
    assert card.count(p.text.split(" · ", 1)[0] + " · at today’s pace") == 1
    assert "pace ₹56.7 Cr" in card and "₹57.1 Cr" not in card
    r = _post(env, h, f"/home/proposals/{tid}/decline?back=ontology")
    assert r.status_code == 303
    with svc.sf() as s, tenant_scope(cid):
        st = {str(x.id): x.status for x in s.scalars(sa.select(Proposal))}
    assert st[pid] == st[tid] == "declined"
    _post(env, h, f"/home/proposals/{tid}/undo?back=ontology")
    with svc.sf() as s, tenant_scope(cid):
        st = {str(x.id): x.status for x in s.scalars(sa.select(Proposal))}
    assert st[pid] == st[tid] == "open"


def test_a_stale_source_and_an_unsubscribe_show_first(night):  # noqa: F811
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        run.status = "partial"
        run.summary = {**(run.summary or {}), "stale_sources": ["erp_db"]}
        m = s.scalars(sa.select(SeriesMeta).where(SeriesMeta.metric == "net_revenue")).first()
        m.stale, m.last_run_id, m.last_good_at = True, rid, dt.date(2026, 10, 30)
        rcp = s.scalars(sa.select(Recipient)).first()
        rcp.status = "unsubscribed"
        record_event(
            s,
            actor="recipient",
            action="recipient.unsubscribed",
            object_type="recipient",
            object_id=rcp.id,
        )
        s.commit()
    page = env.client.get(h + "/home").text
    # Home review #6 (owner, 7 Dec 2026): a source in plain words, never its key
    assert "ERP (MySQL) wasn’t read last night" in page and "Reconnect →" in page
    assert "erp_db" not in page.split("<h1>", 1)[0]
    assert "Net revenue" in page and "from Fri 30 Oct" in page
    assert page.index("wasn’t read last night") < page.index("<h1>Indigo Thread Co.</h1>")
    assert "unsubscribed from" in page and "Recipients →" in page
    (ev,) = _events(svc, cid, "recipient.unsubscribed")
    _post(env, h, f"/home/notices/{ev.id}/dismiss")
    assert "unsubscribed from" not in env.client.get(h + "/home").text


def test_all_caught_up_without_a_recently_accepted_list(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        goal = s.scalars(sa.select(Proposal).where(Proposal.kind == "goal")).one()
        gid = str(goal.id)
        for p in s.scalars(sa.select(Proposal).where(Proposal.id != goal.id)):
            p.status = "declined"
        for q in s.scalars(sa.select(Question)):
            q.status = "skipped"
            q.skipped_until = dt.date(2026, 12, 31)
        s.commit()
    _post(env, h, f"/home/proposals/{gid}/accept")
    page = env.client.get(h + "/home").text
    assert "All caught up" in page
    assert "Recently accepted" not in page  # #92 (owner, 19 Nov 2026): not on Home


def test_another_companys_ids_are_404(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    fake = str(uuid.uuid4())
    assert _post(env, h, f"/home/proposals/{fake}/accept").status_code == 404
    assert _post(env, h, f"/home/questions/{fake}/reply", {"choice": "x"}).status_code == 404
    assert env.client.get(h + f"/home?panel=proposal&p={fake}").status_code == 404


def test_intelligence_is_in_the_top_bar(night):  # noqa: F811
    """Owner, 17 Nov 2026: Home's Intelligence strip became one top-bar button, "Intelligence at
    N%", left of System Health; it opens what raises it (the questions), in place, and its title
    says what the percentage means."""
    env, h, *_ = night
    page = env.client.get(h + "/home").text
    bar = page[page.index('id="app-actions"') :][:2000]
    m = re.search(
        r'<a class="btn intel is-partial" href="([^"]+)"( data-panel)? title="([^"]+)"'
        r' aria-label="Intelligence at (\d+)%"',
        bar,
    )
    assert m, bar
    assert m.group(1) == "/home?panel=othor&amp;subject=questions" and m.group(2)
    assert "% Intelligence means " in m.group(3)
    # the ring, filled to the share, with it inside; the label reads only "Intelligence"
    pct = int(m.group(4))
    assert f'stroke-dasharray="{69.115 * pct / 100:.2f} {69.115:.2f}"' in bar
    assert f"{pct}<tspan" in bar and "<span>Intelligence</span>" in bar
    assert bar.index('class="btn intel') < bar.index('class="btn health') < bar.index("top-more")
    assert 'aria-label="Checks last night"' not in page  # the strip is gone from the page


def test_the_top_bar_and_the_title_row(night):  # noqa: F811
    """M19.5 (owner, 15 Nov 2026): "Updated …" moved to the top bar, left of a ⋯ menu that holds
    History and Run again now; Big Picture Report sits in the title row where "Updated" was (#40
    put it there first). The title is the company's name (#61)."""
    env, h, *_ = night
    page = env.client.get(h + "/home").text
    row = page[page.index('<div class="page-title">') :][:1200]
    # Home review #8/#19 (owner, 7 Dec 2026): Ask by the title keeps its label; Big Picture shows
    # only when it can run (no model here)
    assert "<h1>Indigo Thread Co.</h1>" in row and "<span>Ask Othor AI</span>" in row, row
    assert "Big Picture" not in row
    # System Health moved to the top bar (owner, 17 Nov 2026)
    assert 'class="btn health' not in row
    assert "Updated " not in row
    # Home review #18 (owner, 7 Dec 2026): the ⋯ holds Refresh everything only (the Business
    # Model's history lives on its page), and shows only when a refresh can run
    if "Refresh everything" in page:
        bar = page[page.index(">Updated ") :][:2000]
        assert 'class="use top-more"' in bar and "Refresh everything" in bar
    assert ">History</a>" not in page
    assert "<h1>Home</h1>" not in page


def test_system_health_counts_are_sweep_s_and_the_business_model_s(night):  # noqa: F811
    """0.47.2 (ABG, 4 Dec): System Health said "53 numbers" beside 31 in the Business Model
    (it counted the helper numbers that are never listed) and "10 of 11 checks" beside Sweep's
    "10 / 12" (it left out the outside-numbers check). One count for each, from one place."""
    from othor.web import sweep_view as sv

    env, h, cid, _rid, svc = night
    lights = env.client.get(h + "/home?panel=lights").text
    sweep = env.client.get(h + "/sweep").text
    with svc.sf() as s, tenant_scope(cid):
        runs = sv.detecting_runs(s)
        rv = sv.load(s, svc.settings, runs[0], dt.date(2026, 11, 1))
        listed = [
            k
            for k, m in rv.compiled["metrics"].items()
            if m.get("status") == "active" and m.get("listed") is not False
        ]
    assert len(listed) < sum(
        1 for m in rv.compiled["metrics"].values() if m.get("status") == "active"
    )  # the sample has helper numbers: the case that showed it
    n = len(listed)
    assert f"All {n} numbers computed" in lights or f" of {n} numbers have data" in lights, n
    # 0.61.0: Sweep's Detectors table, Running of all
    ran = int(re.search(r"Running · (\d+)", sweep)[1])  # type: ignore[index]
    total = int(re.search(r'Detectors <span class="hint count">· (\d+)', sweep)[1])  # type: ignore[index]
    want = "All checks ran" if ran == total else f"{ran} of {total} checks ran"
    assert want in lights or f"{ran} of {total} checks ran" in lights, (ran, total)
