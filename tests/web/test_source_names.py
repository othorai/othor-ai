# SPDX-License-Identifier: Apache-2.0
"""A source's plain name (0.26, M26.3) on the sample night: Data sources › Manage suggests one,
built by code from what Othor AI wrote about its tables at the scan; Use saves it in place with
an event; the card and the chat's source tags show it first; empty goes back to the connector's
name."""

from __future__ import annotations

import sqlalchemy as sa

from othor.connectors import naming
from othor.connectors.models import Source
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401


def _src(svc, cid, name="sales_dw") -> Source:
    with svc.sf() as s, tenant_scope(cid):
        src = s.scalars(sa.select(Source).where(Source.name == name)).one()
        s.expunge(src)
        return src


def test_a_suggested_plain_name_is_saved_on_use_and_shown_first(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    src = _src(svc, cid)
    with svc.sf() as s, tenant_scope(cid):
        got = naming.suggest(s, s.get(Source, src.id))
    assert got and got != "sales_dw" and len(got) <= naming.MAX
    page = env.client.get(f"{h}/sources?panel=manage&s={src.id}").text
    assert "Plain name" in page and f"Othor AI suggests “{got}”" in page
    with svc.sf() as s, tenant_scope(cid):
        assert s.get(Source, src.id).display_name is None  # nothing renamed until the owner does
    r = _post(env, h, f"/sources/{src.id}/name", {"display_name": "", "use": "1"})
    assert r.status_code == 200 and "Plain name" in r.text  # back on Manage, in place
    assert _src(svc, cid).display_name == got
    with svc.sf() as s, tenant_scope(cid):
        ev = s.scalars(sa.select(Event).where(Event.action == "source.renamed")).one()
        assert ev.after == {"display_name": got} and ev.before == {"display_name": None}
    assert f"{got} · " in env.client.get(f"{h}/sources").text
    # their own words, cleaned; empty shows the connector's name again
    _post(env, h, f"/sources/{src.id}/name", {"display_name": "  Sales\n records  "})
    assert _src(svc, cid).display_name == "Sales records"
    _post(env, h, f"/sources/{src.id}/name", {"display_name": ""})
    assert _src(svc, cid).display_name is None


def test_finding_words_and_source_titles_use_the_owners_names(night):  # noqa: F811
    """#217 (owner, 30 Nov 2026): with the sources named on Data sources, Sweep, Home, the brief
    and the source's own page say "Sales database" and "ERP", never "sales_dw" or "erp_db"
    where they name a source; the run's stored words keep the keys (rule 2)."""
    from othor.briefs.models import BriefIssue
    from othor.engine.models import Finding

    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        for name, plain in (("sales_dw", "Sales database"), ("erp_db", "ERP")):
            s.scalars(sa.select(Source).where(Source.name == name)).one().display_name = plain
        s.commit()
        cross = next(
            r
            for r in s.scalars(sa.select(Finding).where(Finding.run_id == rid))
            if r.detector == "cross_source" and "count" in (r.body.get("slots") or {})
        )
        stored = cross.body["text"]["title"]
        issues = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).all()
        brief_ids = sorted({str(i.brief_id) for i in issues})
    assert "in sales_dw have no matching" in stored and "in erp_db" in stored
    named = stored.replace("in sales_dw", "in Sales database").replace("in erp_db", "in ERP")
    sweep = env.client.get(f"{h}/sweep").text
    assert named in sweep and stored not in sweep
    home = env.client.get(f"{h}/home").text
    assert "Sales database" in home and "PostgreSQL · sales_dw" not in home
    assert "in sales_dw have no matching" not in home
    for bid in brief_ids:
        page = env.client.get(f"{h}/brief/{bid}").text
        assert "in sales_dw have no matching" not in page and "in erp_db after" not in page
    detail = env.client.get(f"{h}/sources?s={_src(svc, cid).id}").text
    assert "Sales database" in detail
    with svc.sf() as s, tenant_scope(cid):  # nothing the run stored changed
        assert s.get(Finding, cross.id).body["text"]["title"] == stored


def test_finding_words_name_unnamed_sources_in_plain_words(night):  # noqa: F811
    """Quality check, 7 Dec 2026 (0.52): with no plain name given, Indigo's "Two sources
    disagree" finding still said "37 orders in sales_dw have no matching invoice in erp_db" on
    Sweep, Home and the brief. A source the owner hasn't named is said in plain words
    (`naming.spoken`, Home review #6): "the sales database", "the ERP"."""
    from othor.briefs.models import BriefIssue
    from othor.engine.models import Finding

    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        assert not any(src.display_name for src in s.scalars(sa.select(Source)))
        cross = next(
            r
            for r in s.scalars(sa.select(Finding).where(Finding.run_id == rid))
            if r.detector == "cross_source" and "count" in (r.body.get("slots") or {})
        )
        stored = cross.body["text"]["title"]
        brief_ids = sorted({str(i.brief_id) for i in s.scalars(sa.select(BriefIssue)).all()})
    assert "in sales_dw" in stored and "in erp_db" in stored
    spoken = stored.replace("in sales_dw", "in the sales database").replace(
        "in erp_db", "in the ERP"
    )
    sweep = env.client.get(f"{h}/sweep").text
    assert spoken in sweep and "sales_dw" not in sweep and "erp_db" not in sweep
    home = env.client.get(f"{h}/home").text
    assert "in sales_dw" not in home and "in erp_db" not in home
    for bid in brief_ids:
        page = env.client.get(f"{h}/brief/{bid}").text
        assert "in sales_dw" not in page and "in erp_db" not in page


def test_more_in_sweep_names_what_matters(night):  # noqa: F811
    """Brief rules 14 (owner, 7 Dec 2026), on the 1 Nov night: the line under the items reads
    "N more in Sweep", with "· N worse" or "· N good news" when a left-out finding is either,
    links to Sweep, and its counts are code's (the issue's `more`)."""
    import re

    from othor import figures
    from othor.briefs.models import BriefIssue

    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        issue = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).first()
        bid, body = issue.brief_id, issue.body
    assert set(body["more"]) == {"worse", "good news"}
    page = env.client.get(f"{h}/brief/{bid}").text
    assert "more found last night, not in this brief" not in page
    m = re.search(r'href="/sweep">(\d+) more in Sweep([^<]*)<', page)
    assert m, page[page.find("more-line") - 200 : page.find("more-line") + 400]
    n = int(m.group(1))
    assert m.group(0)[len('href="/sweep">') : -1] == figures.more_line(n, body["more"])
