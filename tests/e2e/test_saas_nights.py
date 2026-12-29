# SPDX-License-Identifier: Apache-2.0
"""Lamp Software, the US software-and-services sample company (docs/plans/sample-saas.md):
five real nights, 27 Nov – 1 Dec 2026, then the quiet night of 3 Dec. Each night its sources are
loaded as of that night into their own databases and the nightly run reads them the real way.

Asserts the answer key on 1 Dec (every planted story the Sweep can find, found; the picture
golden), the stories that reach the brief through a watch or a goal instead (pipeline cover,
EMEA cancellations, the Team desk's open roles, ARR and revenue goals), change tags across nights,
the quiet night, replay byte for byte, and the morning brief in US words. Needs `make dev`.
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
from tests.fixtures.sample_saas import nights as saas
from tests.integration.run_world import require_sources
from tests.integration.test_seed import DW_ADMIN, ERP_ADMIN

D = dt.date
NIGHTS = [D(2026, 11, 27) + dt.timedelta(days=i) for i in range(5)]
GOLDEN = D(2026, 12, 1)
QUIET = D(2026, 12, 3)
GOLDEN_FILE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_saas" / "golden_1dec.json"

# the answer key: which planted story each finding is (docs/plans/sample-saas.md)
PATTERN = {
    ("changepoint", "lead_to_opportunity"): "S1",
    ("changepoint", "leads"): "S1",  # more paid-search leads …
    ("changepoint", "marketing_spend"): "S1",  # … for more spend
    ("changepoint", "first_reply_hours"): "S4",
    ("changepoint", "backlog"): "S4",
    ("changepoint", "satisfaction"): "S4",
    ("changepoint", "seat_use"): "S5",
    ("changepoint", "failed_charge_rate"): "S7",
    ("changepoint", "days_to_pay"): "S8",
    ("changepoint", "receivables_open"): "S8",  # slower enterprise payers, held card charges
    ("cross_source", "billing_ledger"): "S10",
}
PLANTED = {"S1", "S4", "S5", "S7", "S8", "S10"}
# stories that reach the brief as a breached watch (Business Model level 3)
WATCHED = {
    "Pipeline cover": "S2",
    "Hours to first reply at the Team desk": "S4",
    "Cancellations in EMEA": "S6",
    "Failed card charges": "S7",
    "Open roles at the Team desk": "S9",
}
US_WORDS = re.compile(r"lakh|crore|\bGST\b|₹|rupee|\bIST\b|\$0(?![.,\d])")


@pytest.fixture(scope="module")
def nights(tmp_path_factory):
    require_sources()
    tmp = tmp_path_factory.mktemp("saas_nights")
    return saas.run_nights(tmp, [*NIGHTS, QUIET], ERP_ADMIN, DW_ADMIN)


def _pattern(f: dict[str, Any]) -> str:
    if f["metric"] == "days_to_pay" and f.get("breakdown_value") == "APAC":
        return "S7"  # failed charges retried: APAC paid later
    return PATTERN.get((f["detector"], f["metric"]), "?")


def picture(n: saas.Nights, night: dt.date) -> dict[str, Any]:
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
                    "value": f.get("breakdown_value") or "",
                    "state": f["state"],
                    "money_k": None
                    if f.get("money") is None
                    else str(round(float(f["money"]) / 1000)),
                }
                for f in found
            ),
            key=lambda x: (x["pattern"], x["detector"], x["metric"], x["breakdown"], x["value"]),
        ),
        "goal_at_risk": sorted(
            r["metric"]
            for r in det
            if r["detector"] == "forecast_breach" and r.get("reason") == "goal at risk"
        ),
        "watches": sorted(
            w["label"] for w in n.out(night, "watches.json") if w["status"] == "breached"
        ),
    }


def test_every_planted_story_is_found_on_1_dec(nights):
    got = picture(nights, GOLDEN)
    assert {f["pattern"] for f in got["findings"]} >= PLANTED, got
    assert "?" not in {f["pattern"] for f in got["findings"]}, got
    assert set(got["watches"]) == set(WATCHED), got["watches"]
    assert {"arr", "revenue"} <= set(got["goal_at_risk"]), got["goal_at_risk"]


def test_the_quarter_end_push_and_the_key_account_are_read_right(nights):
    """S3: bookings bunch at quarter end (a known pattern, never a finding); S5: the quiet
    account is named in its seat-use step, merged into the total it drives."""
    det = nights.out(GOLDEN, "detection.json")
    found = [f for f in nights.out(GOLDEN, "findings.json") if f["status"] == "open"]
    assert not [f for f in found if f["metric"] == "bookings"]
    quiet = [
        r
        for r in det
        if r["detector"] == "changepoint"
        and r["metric"] == "seat_use"
        and r.get("breakdown_value") == saas.co.KEY_ACCOUNTS[0][1]
    ]
    assert quiet and float(quiet[0]["p_value"]) < 1e-6, quiet


def test_the_picture_of_1_dec_is_golden(nights):
    """Story, detector, state and money to $1K against golden_1dec.json (OTHOR_UPDATE_GOLDEN=1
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
        s.add(Recipient(brief_id=brief.id, email=saas.co.OWNER["email"],
                        name=saas.co.OWNER["name"], added_by="test"))  # fmt: skip
        s.commit()
        bid = brief.id
    for night in [*NIGHTS, QUIET]:
        at = dt.datetime.combine(night, dt.time(11, 0), tzinfo=dt.UTC)  # 6:00 AM in New York
        with ctx.sf() as s, tenant_scope(cid):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            out = delivery.deliver_brief(s, ctx.settings, ctx.key, relay, company, bid, night, at)
            s.commit()
        assert out.status == "sent", (night, out.status)
        m = relay.outbox[-1]
        assert not US_WORDS.search(m.subject + m.text), (night, US_WORDS.findall(m.text))
        assert "$" in m.text, night
