# SPDX-License-Identifier: Apache-2.0
"""Home's band (owner, 31 Dec 2026) draws, in dots, the chart of the very finding its headline
names: never another item's or a tile's. Needs `make dev && make seed`."""

from __future__ import annotations

import sqlalchemy as sa

from othor.briefs import service
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.web.brief_view import band_dots
from othor.web.home_view import issue_lead
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def test_the_band_draws_its_own_findings_chart(night):  # noqa: F811
    env, h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        b = service.active(s)[0]
        issue = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == b.id, BriefIssue.run_id == rid)
        ).one()
        body, lead = issue.body, issue_lead(issue.body)
    want = str(band_dots(body, lead))
    assert want
    page = env.client.get(h + "/home").text
    band = page.split('class="weather wx-', 1)[1].split("</section>", 1)[0]
    assert want in band and "weather-dots" in band and page.count('class="wx-dots"') == 1
    # an item without a chart gives none, though others and the tiles have theirs
    items = [
        {**i, "chart": None} if str(i.get("fingerprint")) == lead else i for i in body["items"]
    ]
    assert band_dots({**body, "items": items}, lead) == ""
    assert band_dots(body, None) == "" and band_dots(body, lead, quiet=True) == ""
