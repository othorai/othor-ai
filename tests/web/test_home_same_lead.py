# SPDX-License-Identifier: Apache-2.0
"""Home's brief cards with a shared lead (owner, 21 Nov 2026, indigodemo: Leadership and South vs
West both led with "South fell ₹1.49 Cr…"): the later card has a small line "Shares its top
finding with Leadership" above its own next item as the headline, and counts its findings
without the shared one ("2 more findings"); the brief itself keeps its order (owner, 9 Dec
2026, 0.55.1: the words were "Same lead as Leadership"). The comparison is on each issue's
lead, the finding its headline names, never its first item alone. Needs `make dev && make seed`."""

from __future__ import annotations

import html
from typing import Any

import sqlalchemy as sa

from othor.briefs import service
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.web.home_view import issue_lead
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _second_card(s: Any, lead: Any, issue: BriefIssue, body: dict, title: str) -> Any:
    other = service.create(
        s, {**service.current(s, lead).body, "name": "South vs West"}, actor="test"
    )
    s.add(
        BriefIssue(
            brief_id=other.id,
            brief_version=1,
            run_id=issue.run_id,
            date=issue.date,
            status="ready",
            title=title,
            quiet=False,
            body=body,
            issue_hash=issue.issue_hash,
        )
    )
    s.commit()
    return other


def _lead_issue(s: Any, rid: Any) -> tuple[Any, BriefIssue]:
    lead = service.active(s)[0]
    issue = s.scalars(
        sa.select(BriefIssue).where(BriefIssue.brief_id == lead.id, BriefIssue.run_id == rid)
    ).one()
    return lead, issue


def test_a_second_card_with_the_same_lead_shows_its_next_item(night):  # noqa: F811
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        lead, issue = _lead_issue(s, rid)
        items = issue.body.get("items") or []
        assert len(items) > 2
        other = _second_card(s, lead, issue, issue.body, issue.title)
        first_title, second_title = issue.title, str(items[1]["title"])
        n = len(items)
    page = env.client.get(h + "/home").text
    assert "Same lead as" not in page
    # a small line above the headline; the headline is the card's own next finding (9 Dec 2026)
    assert '<p class="meta"><span>Shares its top finding with Leadership</span></p>' in page
    assert '<p class="headline">' + html.escape(second_title, quote=False)[:40] in page
    assert "· next:" not in page
    # its count leaves out the shared finding
    assert f"{n - 1} more findings · " in page
    assert f'<span class="stack-count">1 of {n - 1}</span>' in page  # its stack, the same count
    assert page.count(html.escape(first_title, quote=False)[:40]) >= 1
    # the brief itself keeps its order
    assert (
        html.escape(first_title, quote=False)[:40] in env.client.get(h + f"/brief/{other.id}").text
    )


def test_one_more_finding_reads_singular(night):  # noqa: F811
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        lead, issue = _lead_issue(s, rid)
        items = issue.body.get("items") or []
        _second_card(s, lead, issue, {**issue.body, "items": items[:2]}, issue.title)
    page = env.client.get(h + "/home").text
    assert "Shares its top finding with Leadership</span>" in page
    assert "1 more finding · " in page


def test_same_first_item_but_another_headline_is_not_a_shared_lead(night):  # noqa: F811
    """An issue made before the one lead rule (0.51, no stored "lead"): its headline named the
    first item that changed tonight, not its first item; the cards' first items match but their
    headlines don't, so neither card says it shares its top finding."""
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        lead, issue = _lead_issue(s, rid)
        items = [dict(i) for i in issue.body.get("items") or []]
        assert len(items) > 1
        items[0]["change"] = "Open · day 4"
        items[0].pop("reads", None)
        items[1]["change"] = "New"
        items[1].pop("reads", None)
        body = {k: v for k, v in issue.body.items() if k != "lead"}
        body["items"] = items
        assert items[0]["fingerprint"] == (issue.body.get("items") or [])[0]["fingerprint"]
        assert issue_lead(body) == items[1]["fingerprint"] != issue_lead(issue.body)
        _second_card(s, lead, issue, body, str(items[1]["title"]))
    page = env.client.get(h + "/home").text
    assert "Shares its top finding" not in page


def test_issue_lead_is_the_stored_lead_else_what_the_headline_named():
    a = {"fingerprint": "a", "change": "Open · day 3"}
    b = {"fingerprint": "b", "change": "New", "reads": "good_news"}
    c = {"fingerprint": "c", "change": "Worse"}
    assert issue_lead({"lead": "c", "items": [a, b, c]}) == "c"
    # before rules 13: the first changed item, good news never while another is there
    assert issue_lead({"items": [a, b, c]}) == "c"
    assert issue_lead({"items": [a, {**b, "reads": None}, c]}) == "b"
    assert issue_lead({"items": [a]}) == "a"
    assert issue_lead({"items": []}) is None
