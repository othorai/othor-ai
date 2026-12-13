# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak Snacks, the US sample company (docs/plans/sample-us.md): five real nights,
27 Nov – 1 Dec 2026, then the quiet night of 3 Dec. Each night its sources are loaded as of that
night into its own databases and the nightly run reads them the real way.

Asserts the answer key on 1 Dec (every planted pattern found, the picture golden), the insights
that carry no money (credit-review pile-up, two groups of order values, promotion leading orders,
the goal at risk), change tags across nights, the quiet night, replay byte for byte, and the
morning brief in US words (no lakh, crore, GST or ₹; no $0). Needs `make dev`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from othor.engine.replay import replay
from tests.fixtures.sample_us import nights as us
from tests.integration.run_world import require_sources
from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN

D = dt.date
NIGHTS = [D(2026, 11, 27) + dt.timedelta(days=i) for i in range(5)]
GOLDEN = D(2026, 12, 1)
QUIET = D(2026, 12, 3)
GOLDEN_FILE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_us" / "golden_1dec.json"

# the answer key: which planted pattern each finding is (docs/11, Sunny Oak)
PATTERN = {
    ("net_hiding_gross", "net_revenue"): "U1",
    ("net_hiding_gross", "orders_value"): "U1",
    ("changepoint", "on_time_shipping"): "U2",
    ("rising_variance", "transit_days"): "U3",
    ("broken_relationship", "freight"): "U5",
    ("changepoint", "freight"): "U5",  # the same freight rise, seen at Cedar Rapids
    ("concentration", "receivables_open"): "U7",
    ("cross_source", "shipped_invoiced"): "U10a",
    ("changepoint", "collections"): "U7",  # the clubs' growth: more cash in each week
}
PLANTED = {"U1", "U2", "U3", "U5", "U7", "U8a", "U8b", "U10a"}
INSIGHTS = ("process_artefact", "bimodal_average", "lead_lag")  # found, no money at stake
US_WORDS = re.compile(r"lakh|crore|\bGST\b|₹|rupee|\bIST\b|\$0(?![.,\d])")


@pytest.fixture(scope="module")
def nights(tmp_path_factory):
    require_sources()
    tmp = tmp_path_factory.mktemp("us_nights")
    return us.run_nights(tmp, [*NIGHTS, QUIET], ERP_ADMIN, DW_ADMIN)


def _pattern(f: dict[str, Any]) -> str:
    if f["detector"] == "missing_records":
        return "U8b" if f["state"] == "measured" else "U8a"
    return PATTERN.get((f["detector"], f["metric"]), "?")


def picture(n: us.Nights, night: dt.date) -> dict[str, Any]:
    found = [f for f in n.out(night, "findings.json") if f["status"] == "open"]
    det = n.out(night, "detection.json")
    return {
        "findings": sorted(
            (
                {
                    "pattern": _pattern(f),
                    "detector": f["detector"],
                    "metric": f["metric"],
                    "breakdown": f.get("breakdown") or "",
                    "state": f["state"],
                    "money_k": None
                    if f.get("money") is None
                    else str(round(float(f["money"]) / 1000)),
                }
                for f in found
            ),
            key=lambda x: (x["pattern"], x["detector"], x["metric"], x["breakdown"]),
        ),
        "insights": sorted(
            {
                r["detector"]
                for r in det
                if r["detector"] in INSIGHTS and r.get("p_value") and float(r["p_value"]) <= 0.001
            }
        ),
        "goal_at_risk": sorted(
            r["metric"]
            for r in det
            if r["detector"] == "forecast_breach" and r.get("reason") == "goal at risk"
        ),
    }


def test_every_planted_pattern_is_found_on_1_dec(nights):
    got = picture(nights, GOLDEN)
    assert {f["pattern"] for f in got["findings"]} >= PLANTED, got
    assert "?" not in {f["pattern"] for f in got["findings"]}, got
    assert got["insights"] == sorted(INSIGHTS)  # U9, U11, U6
    assert got["goal_at_risk"] == ["net_revenue"]  # U4


def test_the_picture_of_1_dec_is_golden(nights):
    """Pattern, detector, state and money to $1K against golden_1dec.json (OTHOR_UPDATE_GOLDEN=1
    rewrites it)."""
    got = picture(nights, GOLDEN)
    if os.environ.get("OTHOR_UPDATE_GOLDEN") == "1":
        GOLDEN_FILE.write_text(json.dumps(got, indent=1) + "\n")
    assert got == json.loads(GOLDEN_FILE.read_text())


def test_change_tags_across_nights(nights):
    seen: dict[str, dt.date] = {}
    for night in NIGHTS:
        for f in nights.out(night, "findings.json"):
            if f["status"] != "open":
                continue
            if f["fingerprint"] in seen:
                assert f["change"] != "New", (night, f["detector"], f["metric"])
            else:
                assert f["change"] == "New", (night, f["detector"], f["metric"], f["change"])
                seen[f["fingerprint"]] = night


def test_the_quiet_night(nights):
    doc = nights.out(QUIET, "outputs.json")["sweep"]
    assert doc["counts"]["new"] == 0, doc["counts"]


def test_every_night_replays(nights):
    with tenant_scope(nights.company_id):
        for night, rid in sorted(nights.runs.items()):
            assert replay(nights.ctx, rid).ok, night


def test_the_morning_brief_reads_american(nights):
    """The Leadership brief of each night, as emailed: sent, in dollars, no Indian terms."""
    from othor.briefs.models import Brief, Recipient
    from othor.mail import delivery
    from othor.mail.relay import MemoryRelay

    ctx, cid = nights.ctx, nights.company_id
    relay = MemoryRelay()
    with ctx.sf() as s, tenant_scope(cid):
        brief = s.scalars(sa.select(Brief)).first()
        s.add(Recipient(brief_id=brief.id, email=us.co.OWNER["email"], name=us.co.OWNER["name"],
                        added_by="test"))  # fmt: skip
        s.commit()
        bid = brief.id
    for night in [*NIGHTS, QUIET]:
        at = dt.datetime.combine(night, dt.time(12, 0), tzinfo=dt.UTC)  # 6:00 AM in Iowa
        with ctx.sf() as s, tenant_scope(cid):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            out = delivery.deliver_brief(s, ctx.settings, ctx.key, relay, company, bid, night, at)
            s.commit()
        assert out.status == "sent", (night, out.status)
        m = relay.outbox[-1]
        assert not US_WORDS.search(m.subject + m.text), (night, US_WORDS.findall(m.text))
        assert "$" in m.text, night
