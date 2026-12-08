# SPDX-License-Identifier: Apache-2.0
"""Entries Othor AI's own people set up for a customer (owner, 27 Nov 2026): the document and the
Business Model page say "Set up for you by Othor AI", never "Yours". The rule: the person who made
the change has an email at the staff domain (OTHOR_STAFF_DOMAIN, othor.ai by default; empty = off)
and the company isn't Othor's own."""

from __future__ import annotations

from othor.bm_document import build as b
from othor.core import staff
from othor.core.config import Settings
from othor.core.models import AppUser, Company
from othor.core.tenancy import system_scope, tenant_scope
from othor.ontology import service
from tests.unit.bm_document.conftest import TODAY


def _user(bm, email: str) -> str:
    with bm.sf() as s, system_scope("test"):
        u = AppUser(email=email, name="Someone")
        s.add(u)
        s.commit()
        return str(u.id)


def _set_goal(bm, actor: str) -> None:
    with bm.sf() as s, tenant_scope(bm.cid):
        g = next(r for r in service.active(s, ["goal"]) if r.key == "fy27_net_revenue")
        body = {**g.body, "target": "650000000"}
        service.apply(s, [service.put("goal", g.key, body)], actor=actor, reason="t")
        s.commit()


def _goal_set_by(bm, settings):
    with bm.sf() as s, tenant_scope(bm.cid):
        d = b.build(s, settings, bm.company(s), TODAY)
        s.commit()
    return next(e for e in d.entries() if (e.type, e.key) == ("goal", "fy27_net_revenue")).set_by


def test_a_change_by_othor_ai_staff_is_set_up_for_you(bm, settings):
    _set_goal(bm, _user(bm, "support@othor.ai"))
    got = _goal_set_by(bm, settings)
    assert got is not None and got[1] == "Set up for you by Othor AI"
    assert "you" not in got[2].replace("for you", "")  # never "changed by you"


def test_the_owners_own_change_stays_yours(bm, settings):
    _set_goal(bm, _user(bm, "md@indigothread.example"))
    got = _goal_set_by(bm, settings)
    assert got is not None and got[1] == "Yours"


def test_off_without_a_staff_domain_and_in_othors_own_company(bm, settings, tmp_path):
    _set_goal(bm, _user(bm, "support@othor.ai"))
    off = Settings(_env_file=None, data_dir=str(tmp_path / "d2"), staff_domain="")  # type: ignore[call-arg]
    assert _goal_set_by(bm, off)[1] == "Yours"
    with bm.sf() as s, system_scope("test"):
        c = s.get(Company, bm.cid)
        assert c is not None
        c.slug = "othor"
        s.commit()
    assert _goal_set_by(bm, settings)[1] == "Yours"


def test_own_company_by_slug_or_website():
    assert staff.own_company(Company(slug="othor", name="Othor AI"), "othor.ai")
    assert staff.own_company(
        Company(slug="acme", name="X", website="https://www.othor.ai/"), "othor.ai"
    )
    assert not staff.own_company(Company(slug="acmelife", name="Acme Life (pilot)"), "othor.ai")


def test_the_numbers_tab_set_by_says_it_too():
    from othor.web.direction_view import cell

    body = {"good_when": "up", "good_by": "you", "good_at": "2026-11-20"}
    assert cell(body, [], "orders", None)["by"] == "You, 20 Nov"
    assert cell(body, [], "orders", None, staff=True)["by"] == "Set up for you by Othor AI, 20 Nov"


def test_the_business_model_page_says_it_too(bm, settings):
    from othor.web.ontology_view import cited

    staff_id = _user(bm, "support@othor.ai")
    with bm.sf() as s, tenant_scope(bm.cid):
        assert cited(s, {}, None, by=staff_id) == "Set up for you by Othor AI"
        assert cited(s, {}, None, by="owner-1") == "Your Business Model"
