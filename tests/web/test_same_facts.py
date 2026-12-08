# SPDX-License-Identifier: Apache-2.0
"""One night facts record (0.51): on the sample company's 1 Nov night, the lead, each item's tag
and the counts are the same on every surface, and they are the record's (`othor.night_facts`).

The brief's headline and first item, Home's hero, the email subject, Sweep's tags, System Health's
counts and the record are compared. Before 0.51 Home's hero, the brief's headline, the brief card
and Big Picture each led with a different item (#308), the headline said "Still open, day 56" over
an item tagged Better (#315), and "Since yesterday: 1 new" sat over a page with no New item (#317
c). Needs `make dev && make seed`.
"""

from __future__ import annotations

import html
import re

import sqlalchemy as sa

from othor import night_facts
from othor.briefs import service, title
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.engine.models import Run
from othor.engine.store import RunFiles, read_json
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_same_counts import _text
from tests.web.test_sweep_web import night  # noqa: F401


def test_every_surface_shows_the_records_lead_tags_and_counts(night):  # noqa: F811
    env, h, cid, rid, svc = night
    from othor.mail.messages import BriefMail, brief_subject
    from othor.web import sweep_view as sv

    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        # the record is stored with the run and its hash is in the run's outputs
        files = RunFiles(svc.settings.runs_dir(cid), rid)
        stored = read_json(files.outputs / night_facts.FILE)
        assert stored and (read_json(files.outputs_json) or {})["facts"] == night_facts.summary(
            stored
        )
        rec = night_facts.for_run(s, svc.settings, run)
        assert rec == stored
        default = next(b for b in service.active(s) if b.is_default)
        issue = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == default.id, BriefIssue.run_id == rid)
        ).one()
        body = dict(issue.body)
        rv = sv.load(s, svc.settings, run, run.run_date)
        assert rv is not None
        subject = brief_subject(
            BriefMail(
                "Indigo Thread",
                "indigothread",
                "Asia/Kolkata",
                default.name,
                issue.date,
                body,
                {"title": issue.title},
                "simple",
                run.number,
                None,
            )
        )
        s.expunge_all()

    items = body.get("items") or []
    assert items, "the sample night's brief has items"
    lead = night_facts.lead(rec)
    # the lead: the record's, the issue's, its first item; the headline names it
    assert lead == body["lead"] == items[0]["fingerprint"] == night_facts.lead(rec, default.id)
    found = night_facts.shown(rec, read_json(files.outputs / "findings.json") or [])
    head = title.headline([next(f for f in found if f["fingerprint"] == lead)])
    tag = night_facts.fact(rec, lead)["tag"]
    assert title.STILL_OPEN.sub("", body["title"]) == head
    assert body["title"].startswith("Still open, day ") == (tag not in night_facts.CHANGED)
    first = str(items[0]["title"]).rstrip(".")
    assert first in subject

    # each item's tag and age: the record's, on the brief and on Sweep
    by = night_facts.by_fingerprint(rec)
    for n, i in enumerate(items, 1):
        x = by[i["fingerprint"]]
        assert i["change"] == night_facts.change_word(x["tag"], x["nights_open"])
        assert x["briefs"][str(default.id)] == {"item": n}
        f = sv.finding(rv, i["fingerprint"])
        assert f is not None and f["change"] == i["change"]
        assert int(f["days_open"]) == x["nights_open"]
    for r in body.get("still_open") or []:  # "Still open · N days" are its nights open
        assert r["days"] == by[r["fingerprint"]]["nights_open"]

    # "Since yesterday" counts what the issue shows (#317 c)
    shown = [by[i["fingerprint"]]["tag"] for i in items] + [
        by[r["fingerprint"]]["tag"] for r in body.get("still_open") or []
    ]
    since = body["since"]
    assert since["new"] == shown.count("New") and since["worse"] == shown.count("Worse")

    # the pages
    home = env.client.get(h + "/home").text
    brief = env.client.get(f"{h}/brief/{default.id}").text
    lights = _text(env.client.get(h + "/home?panel=lights").text)
    hero = home.split('class="weather-headline"', 1)[-1][:600]  # Home's hero
    assert html.escape(body["title"], quote=False)[:40] in hero
    assert html.escape(body["title"], quote=False)[:40] in brief
    counts = night_facts.counts(rec)
    m = re.search(r"([\d,]+) findings? open in all", lights)
    assert m and int(m[1].replace(",", "")) == counts["open"]
    for k, w in (("new", "new"), ("worse", "worse"), ("better", "better")):
        if counts[k]:
            assert f"{counts[k]} {w}" in lights
    checks = rec["night"]["checks"]
    assert f"{checks['ran']} of {checks['total']} checks ran" in lights


def test_an_old_night_gets_its_record_from_its_sealed_files(night):  # noqa: F811
    """A night sealed before 0.51 has no stored record: it is made at display from its files, the
    same as the stored one, and nothing stored changes."""
    _env, _h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        files = RunFiles(svc.settings.runs_dir(cid), rid)
        path = files.outputs / night_facts.FILE
        stored = read_json(path)
        path.unlink()
        night_facts._MEMO.clear()
        try:
            again = night_facts.for_run(s, svc.settings, run)
        finally:
            night_facts._MEMO.clear()
    assert not path.exists()
    assert again["night"] == stored["night"]
    assert again["findings"] == stored["findings"]
