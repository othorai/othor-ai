# SPDX-License-Identifier: Apache-2.0
"""Brief rules 18 (0.61.0): "Also worth a look" on the brief page, on the 1 Nov night. A
two-systems card has Confirm (its Home question's two replies) for an admin, in place: the
answer is a Business Model record and an event, and the card then reads "Confirmed: …". The
read-only link shows the part with no Confirm and no link to Sweep."""

from __future__ import annotations

import datetime as dt
import html
import re

import sqlalchemy as sa

from othor.briefs.models import BriefIssue, Recipient
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.mail import links
from othor.ontology.models import Question
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _issue(svc, cid):
    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(sa.select(BriefIssue)).all()
        got = [r for r in rows if (r.body or {}).get("also_items")]
        assert got, "the 1 Nov night has an Also worth a look part"
        return got[0].brief_id, got[0].id, got[0].body["also_items"]


def test_the_part_follows_the_items_with_confirm_for_an_admin(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    bid, _iid, also = _issue(svc, cid)
    assert 1 <= len(also) <= 3
    assert all(a["rank"] > 1 for a in also)  # never the lead
    page = env.client.get(f"{h}/brief/{bid}").text
    assert "Also worth a look" in page
    assert page.index("Also worth a look") > page.index("brief-item")
    kinds = {a["kind"] for a in also}
    if "nomoney" in kinds:
        assert "No money linked" in page
    (cf,) = [a for a in also if a["kind"] == "confirm"][:1]
    with svc.sf() as s, tenant_scope(cid):
        q = s.scalars(
            sa.select(Question).where(Question.fingerprint == f"finding:{cf['fingerprint']}")
        ).one()
        replies = [r for r in q.quick_replies if r.endswith(" is right")]
        qid = q.id
    assert len(replies) == 2
    for r in replies:  # the reply sent is the question's own; its button names the source
        assert f'name="choice" value="{html.escape(r)}"' in page
    assert f"/brief/{bid}/confirm/{qid}" in page and "data-inplace" in page

    tok = env.csrf(f"{h}/brief/{bid}")
    r = env.client.post(
        f"{h}/brief/{bid}/confirm/{qid}",
        data={"csrf": tok, "choice": replies[0]},
        headers={"referer": f"{h}/brief/{bid}"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"] == f"/brief/{bid}"
    with svc.sf() as s, tenant_scope(cid):
        q = s.get(Question, qid)
        assert q.status == "answered"
        assert f"{q.answer_text} is right" == replies[0]  # stored as the side, as Home stores it
        ev = s.scalars(
            sa.select(Event).where(Event.action == "question.answered", Event.object_id == str(qid))
        ).all()
        assert len(ev) == 1
    after = env.client.get(f"{h}/brief/{bid}").text
    assert "Confirmed: " in after
    assert f"/brief/{bid}/confirm/{qid}" not in after


def test_confirm_refuses_a_reply_that_is_not_one_of_the_two(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    bid, _iid, also = _issue(svc, cid)
    (cf,) = [a for a in also if a["kind"] == "confirm"][:1]
    with svc.sf() as s, tenant_scope(cid):
        q = s.scalars(
            sa.select(Question).where(Question.fingerprint == f"finding:{cf['fingerprint']}")
        ).one()
        qid = q.id
    tok = env.csrf(f"{h}/brief/{bid}")
    r = env.client.post(
        f"{h}/brief/{bid}/confirm/{qid}", data={"csrf": tok, "choice": "Delete it"},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 404
    with svc.sf() as s, tenant_scope(cid):
        assert s.get(Question, qid).status == "open"


def test_the_read_only_link_shows_the_part_without_confirm(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    bid, iid, _also = _issue(svc, cid)
    with svc.sf() as s, tenant_scope(cid):
        rc = Recipient(brief_id=bid, email="priya@indigothread.example", name="Priya Menon",
                       added_by="test")  # fmt: skip
        s.add(rc)
        s.flush()
        token, _row = links.issue(
            s, svc.key, cid, recipient_id=rc.id, brief_issue_id=iid, purpose="open",
            now=env.clock.t if hasattr(env.clock, "t") else dt.datetime.now(dt.UTC),
        )  # fmt: skip
        s.commit()
    env.client.cookies.clear()
    page = env.client.get(f"{h}/l/{token}").text
    assert "Also worth a look" in page
    assert "/confirm/" not in page
    assert not re.search(r'href="/sweep#also-found"', page)


def test_the_email_and_the_pdf_carry_the_part_without_confirm(night):  # noqa: F811
    from othor.briefs.models import Brief
    from othor.core import fmt
    from othor.core.models import Company
    from othor.mail import delivery, messages
    from othor.web import brief_pdf
    from othor.web import brief_view as bvw

    _env, _h, cid, _rid, svc = night
    bid, iid, also = _issue(svc, cid)
    with svc.sf() as s, tenant_scope(cid):
        co = s.get(Company, cid)
        m = delivery.brief_mail(s, co, s.get(Brief, bid), s.get(BriefIssue, iid), svc.settings)
        msg = messages.brief_email(
            m, to="owner@example.com", open_url="#", unsubscribe_url="#", settings=svc.settings
        )
        day = s.get(BriefIssue, iid).date
        bv = bvw.load(s, svc.settings, bid, day, day, issue_id=iid)
        with fmt.money_style(m.currency):
            pdf_html = brief_pdf.env.get_template("brief.html").render(
                **brief_pdf.context(s, svc.settings, co, bv, m, charts=True, appendix=False)
            )
    shown = m.body["also_items"][0]["title"]
    assert len(m.body["also_items"]) == len(also)
    for doc in (msg.html, msg.text, pdf_html):
        assert "Also worth a look" in doc or "ALSO WORTH A LOOK" in doc.upper()
        assert shown in html.unescape(doc)  # in today's words, as the page shows it
        assert "/confirm/" not in doc
    assert "<svg" in pdf_html.split("Also worth a look", 1)[1].split("</table>", 1)[0]


def test_the_night_reads_the_records_not_yet_due_beside_the_overdue_ones(night):  # noqa: F811
    from othor.engine.store import RunFiles, read_json

    _env, _h, cid, rid, svc = night
    files = RunFiles(svc.settings.runs_dir(cid), rid)
    keys = [k for p in sorted(files.inputs.glob("probes_*.json")) for k in read_json(p)["keys"]]
    left = {k["key"]: k for k in keys if k["side"] == "left"}
    recent = {k["key"]: k for k in keys if k["side"] == "left_recent"}
    assert left and set(recent) == set(left)  # one list per rule, beside its overdue one
    for key, k in recent.items():
        assert k["rows"], key
        overdue = {r[0] for r in left[key]["rows"]}
        assert not overdue & {r[0] for r in k["rows"]}  # a record is due or not, never both
        assert max(r[1] for r in k["rows"]) <= "2026-11-01"


def _keys(svc, cid) -> set[str]:
    from othor.connectors.models import Source

    with svc.sf() as s, tenant_scope(cid):
        return {str(x.name) for x in s.scalars(sa.select(Source))}


def _texts(x) -> list[str]:
    if isinstance(x, dict):
        return [t for v in x.values() for t in _texts(v)]
    if isinstance(x, list):
        return [t for v in x for t in _texts(v)]
    return [x] if isinstance(x, str) else []


def test_no_also_worth_a_look_word_names_a_database(night):  # noqa: F811
    """0.53: plain copy never names a source by its key ("sales_dw"): not the stored words, not
    the page (cards and Confirm), the read-only link, the email or the PDF."""
    from othor.briefs.models import Brief
    from othor.core import fmt
    from othor.core.models import Company
    from othor.mail import delivery, messages
    from othor.web import brief_pdf
    from othor.web import brief_view as bvw

    env, h, cid, _rid, svc = night
    keys = _keys(svc, cid)
    assert {"sales_dw", "erp_db"} <= keys
    bid, iid, also = _issue(svc, cid)
    stored = " ".join(_texts(also))
    page = env.client.get(f"{h}/brief/{bid}").text
    part = page.split(">Also worth a look", 1)[1].split("</section>", 1)[0]
    shown = [t for t in re.findall(r">([^<>]+)<", part) if t.strip()]
    with svc.sf() as s, tenant_scope(cid):
        co = s.get(Company, cid)
        iss = s.get(BriefIssue, iid)
        m = delivery.brief_mail(s, co, s.get(Brief, bid), iss, svc.settings)
        msg = messages.brief_email(
            m, to="owner@example.com", open_url="#", unsubscribe_url="#", settings=svc.settings
        )
        bv = bvw.load(s, svc.settings, bid, iss.date, iss.date, issue_id=iid)
        with fmt.money_style(m.currency):
            pdf = brief_pdf.env.get_template("brief.html").render(
                **brief_pdf.context(s, svc.settings, co, bv, m, charts=True, appendix=False)
            )
        rc = Recipient(brief_id=bid, email="reader@indigothread.example", name="R", added_by="t")
        s.add(rc)
        s.flush()
        token, _row = links.issue(
            s, svc.key, cid, recipient_id=rc.id, brief_issue_id=iid, purpose="open",
            now=env.clock.t,
        )  # fmt: skip
        s.commit()
    shown_body = " ".join(_texts(m.body["also_items"]))

    def part_of(doc: str) -> str:
        low = doc.upper()
        at = low.find("ALSO WORTH A LOOK")
        assert at >= 0
        return doc[at : at + 20000]

    env.client.cookies.clear()
    link = env.client.get(f"{h}/l/{token}").text
    docs = {
        "stored": stored,
        "shown": shown_body,
        "page": " ".join(shown),
        "email": part_of(msg.html),
        "text": part_of(msg.text),
        "pdf": part_of(pdf),
        "link": " ".join(re.findall(r">([^<>]+)<", part_of(link))),
    }
    for where, doc in docs.items():
        for k in keys:
            assert not re.search(rf"\b{re.escape(k)}\b", doc), (where, k)
