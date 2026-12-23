# SPDX-License-Identifier: Apache-2.0
"""Plans in the app, release 1 (owner, 16 Dec 2026; docs/plans/app-plans-billing.md): where
OTHOR_BILLING is on, a trial is Scale 100 and ends on Free with nothing deleted; Billing & plans
is its own page below Settings; a feature the plan doesn't include asks for itself in place;
the people and AI limits follow the plan. Without OTHOR_BILLING nothing changes."""

from __future__ import annotations

import datetime as dt
import html
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor import plans, trials
from othor.core import licence
from othor.core.models import Company, Event
from othor.core.tenancy import system_scope
from tests.conftest import _TEST_SIGNER
from tests.web.conftest import make_env, signup

H = "http://indigothread.othor.localhost"


def _licence(features: list[str]) -> str:
    return licence.sign(
        _TEST_SIGNER[0],  # type: ignore[arg-type]
        {
            "id": "lic_plans",
            "customer": "Tests",
            "edition": "enterprise",
            "features": ["multi_company", *features],
            "limits": {},
            "issued": "2026-01-01",
            "expires": None,
        },
    )


def _env(tmp: Path, **kw: Any) -> Any:
    base = {
        "signup": "open",
        "trial_days": 14,
        "support_email": "support@othor.ai",
        "billing": "plans",
        "licence": _licence(["forecasts", "members"]),
    }
    return make_env(tmp, **{**base, **kw})


def _text(page: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def _company(env: Any) -> Company:
    svc = env.app.state.services
    with svc.sf() as s, system_scope("test"):
        return s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()


def _set(env: Any, **values: Any) -> None:
    svc = env.app.state.services
    with svc.sf() as s, system_scope("test"):
        c = s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()
        for k, v in values.items():
            setattr(c, k, v)
        s.commit()


def test_a_trial_is_scale_100_with_billing_and_plans_below_settings(tmp_path: Path) -> None:
    with _env(tmp_path) as env:
        signup(env)
        c = _company(env)
        assert (c.plan, c.plan_numbers) == ("scale", 100) and c.plan_until == c.trial_ends_at
        home = _text(env.client.get(H + "/home").text)
        assert "Scale 100 · Free trial · 14 days left · See all plans" in home
        page = env.client.get(H + "/billing")
        assert page.status_code == 200
        text = _text(page.text)
        assert "Billing & plans" in text and "Your plan" in text
        assert "Scale 100 Free trial · 14 days left" in text
        assert "Free: your top 20 numbers, 1 user · nothing is deleted" in text
        # the menu: Billing & plans right after Settings
        menu = page.text
        assert menu.index(">Settings</a>") < menu.index(">Billing &amp; plans</a>")
        # three plans up to 10,000; Growth picked first, yearly first, in the company's currency
        assert "Growth 100" in text and "Scale 100" in text
        # a user a year (owner, 23 Dec 2026: per user, Scale 1.5 × Growth)
        assert "₹5,000 a user a year · up to 100 numbers" in text
        assert "₹7,500 a user a year · up to 100 numbers" in text
        assert (
            "10,000" in text
            and "More than 10,000" in text
            and "Priced for your company" not in text
        )
        assert "Your trial plan" in text and "After your trial" in text
        # the bar: one user's price × the company's users now (one after sign-up)
        assert "Growth 100 · ₹5,000 a year" in text and "Upgrade to Growth 100" in text
        assert "1 user at ₹5,000 a user · GST is added to the invoice" in text
        # the pickers redraw the choice in place
        part = env.client.get(
            H + "/billing?size=400&cycle=monthly&cur=usd&pick=scale",
            headers={"HX-Request": "true"},
        ).text
        assert "Scale 400 · $15.00 a month" in _text(part)
        assert "$15.00 a user a month · up to 400 numbers" in _text(part)
        # Enterprise appears only on "More than 10,000" (owner, 17 Dec 2026)
        big = _text(env.client.get(H + "/billing?size=10001", headers={"HX-Request": "true"}).text)
        assert "Priced for your company" in big and "Growth 100" not in big and "Talk to us" in big
        ten = _text(
            env.client.get(
                H + "/billing?size=10000&pick=growth", headers={"HX-Request": "true"}
            ).text
        )
        assert "Growth 10,000" in ten and "Priced for your company" not in ten
        assert "Any number of users, with members who see only their part" in _text(part)
        assert "2M AI tokens a month" in _text(part)
        assert not re.search(r"Up to [\d,]+ users", _text(part))


def test_the_trial_ends_on_free_with_nothing_deleted(tmp_path: Path) -> None:
    with _env(tmp_path) as env:
        signup(env)
        svc = env.app.state.services
        env.clock.tick(days=11, hours=1)
        trials.tick(svc.sf, svc.settings, env.relay, svc.auth, env.clock())
        sent = [m for m in env.relay.outbox if "trial ends" in m.subject]
        assert len(sent) == 1 and "Scale 100" in sent[0].subject and "moves to Free" in sent[0].text
        env.clock.tick(days=3)
        assert trials.tick(svc.sf, svc.settings, env.relay, svc.auth, env.clock()) == 1
        c = _company(env)
        assert c.deleted_at is None and c.purge_after is None  # not closed
        assert (c.plan, c.trial_ends_at) == ("free", None)
        assert any(m.subject.endswith("is now on Free") for m in env.relay.outbox)
        with svc.sf() as s, system_scope("test"):
            ev = s.scalars(sa.select(Event).where(Event.action == "plan.trial_ended")).one()
        assert ev.before["plan"] == "scale" and ev.after["plan"] == "free"
        assert env.client.get(H + "/home").status_code == 200  # still signed in, still there
        text = _text(env.client.get(H + "/billing").text)
        assert "Free Your plan" in text and "Your top 20 numbers, 1 user" in text


def test_a_feature_not_on_the_plan_asks_for_itself_in_place(tmp_path: Path) -> None:
    pytest.importorskip("othor_ee")  # the open core has no Forecasts or People
    with _env(tmp_path) as env:
        signup(env)
        _set(env, plan="free", plan_numbers=20, plan_until=None, trial_ends_at=None)
        r = env.client.get(H + "/forecasts")
        assert r.status_code == 200
        text = _text(r.text)
        assert "Forecasts are on Growth" in text and "On Growth · See all plans" in text
        assert "From ₹500 a user a month, on Growth 100" in text
        # its menu item stays, with the plan's tag
        assert re.search(
            r'href="/forecasts"[^>]*>.*?<span class="tag plan"[^>]*>Growth</span>', r.text
        )
        # a partial or an action is refused, never half-drawn
        assert env.client.get(H + "/forecasts", headers={"HX-Request": "true"}).status_code == 403
        # on Growth it is there again
        _set(env, plan="growth", plan_numbers=400)
        r = env.client.get(H + "/forecasts")
        assert "Forecasts are on Growth" not in _text(r.text)
        assert 'class="tag plan"' not in r.text


def test_the_people_limit_and_the_ai_allowance_follow_the_plan(tmp_path: Path) -> None:
    pytest.importorskip("othor_ee")  # the open core has no Forecasts or People
    with _env(tmp_path) as env:
        signup(env)
        _set(env, plan="free", plan_numbers=20, plan_until=None, trial_ends_at=None)
        c = _company(env)
        assert plans.ai_cap(c, env.app.state.services.settings) == 50_000
        _set(env, ai_cap_tokens=7_000)  # a hand-set allowance still wins
        assert plans.ai_cap(_company(env), env.app.state.services.settings) == 7_000
        from othor_ee.members import invites

        svc = env.app.state.services
        today = dt.date(2026, 12, 16)
        assert invites.users_limit(svc.settings, today, _company(env)) == 1  # Free: 1 user
        # a paid plan is priced per user, with any number of users (owner, 23 Dec 2026)
        _set(env, plan="growth", plan_numbers=100, ai_cap_tokens=None)
        page = _text(env.client.get(H + "/people").text)
        assert "users on Growth" not in page
        assert invites.users_limit(svc.settings, today, _company(env)) is None


def test_people_at_the_cap_say_what_allows_more() -> None:
    from othor.web import billing_view

    on = SimpleNamespace(billing="plans")
    # a paid plan takes any number of users (owner, 23 Dec 2026): no cap, no line
    assert billing_view.seats(SimpleNamespace(plan="growth", plan_numbers=400), on, 10) is None
    assert billing_view.seats(SimpleNamespace(plan="scale", plan_numbers=10000), on, 900) is None
    assert billing_view.seats(SimpleNamespace(plan="free", plan_numbers=20), on, 1) == {
        "text": "1 of 1 users on Free",
        "full": True,
        "more": "Invite more on Growth 100",
    }
    assert billing_view.seats(SimpleNamespace(plan="free", plan_numbers=20), on, 1)["more"] == (
        "Invite more on Growth 100"
    )
    assert (
        billing_view.seats(SimpleNamespace(plan="growth"), SimpleNamespace(billing=""), 3) is None
    )


def test_an_admin_sees_billing_read_only() -> None:
    from othor.web import billing_view

    on = SimpleNamespace(billing="plans", ai_monthly_tokens=0)
    co = SimpleNamespace(
        plan="growth", plan_numbers=400, plan_until=plans.GRANT_UNTIL, trial_ends_at=None,
        plan_cycle=None, currency="INR", timezone="Asia/Kolkata", ai_cap_tokens=None,
    )  # fmt: skip
    now = dt.datetime(2026, 12, 16, tzinfo=dt.UTC)
    admin = SimpleNamespace(is_super_admin=False)
    b = billing_view.view(co, on, admin, "Uday Kamath", 4, 320_000, now)
    assert (
        not b.can_buy and b.owner_line == "Only Uday Kamath, the super admin, can change the plan"
    )
    assert b.title == "Growth 400" and b.tag == "Given until 31 Jan 2027"
    assert [u["value"] for u in b.use] == [
        "Counted after the first night", "4", "320k of 1M tokens",
    ]  # fmt: skip
    b = billing_view.view(co, on, admin, "Uday Kamath", 4, 320_000, now, watched=324)
    assert b.use[0]["value"] == "324 of 400" and not b.use[0]["over"]
    assert b.suggestion and b.suggestion["title"] == "Suggested: Growth 400"
    assert b.suggestion["button"] == "Keep Growth 400"  # given months of the same plan
    # a total is one user's price × the company's users now (owner, 23 Dec 2026)
    assert b.suggestion["sub"].endswith("· ₹40,000 a year for 4 users")
    assert b.choice.bar_title == "Growth 400 · ₹40,000 a year"
    assert b.choice.bar_sub == "Your plan · 4 users at ₹10,000 a user" or b.choice.bar_sub == (
        "4 users at ₹10,000 a user · GST is added to the invoice"
    )
    growth = next(card for card in b.choice.cards if card.plan == "growth")
    assert (growth.price, growth.per) == ("₹10,000", "a user a year · up to 400 numbers")
    assert "Any number of users, with members who see only their part" in growth.points
    co.plan, co.plan_numbers = "growth", 100
    b = billing_view.view(co, on, admin, "Uday Kamath", 4, 0, now, watched=324)
    assert b.suggestion["button"] == "Upgrade to Growth 400"
    co.plan, co.plan_numbers = "growth", 400
    boss = billing_view.view(co, on, SimpleNamespace(is_super_admin=True), "Uday", 4, 0, now)
    assert boss.can_buy and boss.choice.pick == "growth"


def test_without_billing_nothing_changes(tmp_path: Path) -> None:
    with _env(tmp_path, billing="") as env:
        signup(env)
        c = _company(env)
        assert c.plan is None and c.trial_ends_at is not None
        assert env.client.get(H + "/billing").status_code == 404
        home = env.client.get(H + "/home").text
        assert "Billing & plans" not in home and "Talk to us to continue" in home
        _set(env, plan="free", plan_numbers=20)  # even a plan set by hand: the licence decides
        assert "Scale" not in _text(env.client.get(H + "/home").text)
        try:
            import othor_ee  # noqa: F401
        except ImportError:
            return
        r = env.client.get(H + "/forecasts")
        assert r.status_code == 200 and "Forecasts are on Growth" not in _text(r.text)


def test_choose_a_plan_is_folded_until_asked_for(tmp_path: Path) -> None:
    """Owner, 17 Dec 2026 (was: open on Free and the trial, then a folded line): the plans are
    hidden on every plan until "See all plans" ("Change plan" on a paid plan) shows them in place;
    a picker's redraw stays shown."""
    choose = re.compile(r'<section class="plan-choose" id="choose"[^>]*?( hidden)?>')
    with _env(tmp_path) as env:
        signup(env)
        page = env.client.get(H + "/billing").text  # the trial
        assert choose.search(page).group(1) == " hidden"
        assert re.search(r'href="#choose" data-unfold[^>]*>See all plans</a>', page)
        _set(env, plan="free", plan_numbers=20, plan_until=None, trial_ends_at=None)
        assert choose.search(env.client.get(H + "/billing").text).group(1) == " hidden"
        _set(env, plan="growth", plan_numbers=400, plan_cycle="yearly")
        page = env.client.get(H + "/billing").text
        assert (
            choose.search(page).group(1) == " hidden"
            and "›" not in page.split('id="choose"')[1][:200]
        )
        assert re.search(r'href="#choose" data-unfold[^>]*>Change plan</a>', page)
        part = env.client.get(H + "/billing?size=1000", headers={"HX-Request": "true"}).text
        assert choose.search(part).group(1) is None


def test_an_admin_on_a_paid_plan_sees_the_fold_with_see_plans() -> None:
    from othor.web import billing_view

    on = SimpleNamespace(billing="plans", ai_monthly_tokens=0)
    co = SimpleNamespace(
        plan="growth", plan_numbers=400, plan_until=None, trial_ends_at=None,
        plan_cycle="yearly", currency="INR", timezone="Asia/Kolkata", ai_cap_tokens=None,
    )  # fmt: skip
    now = dt.datetime(2026, 12, 16, tzinfo=dt.UTC)
    b = billing_view.view(co, on, SimpleNamespace(is_super_admin=False), "Uday", 2, 0, now)
    assert b.folded and b.action == "See all plans"
    boss = billing_view.view(co, on, SimpleNamespace(is_super_admin=True), "Uday", 2, 0, now)
    assert boss.folded and boss.action == "Change plan"


def test_the_free_trial_is_for_one_person_and_a_paid_plan_has_no_cap(tmp_path: Path) -> None:
    """Owner, 23 Dec 2026: the 14-day free trial allows only one user; inviting a second is
    refused with a line to Billing & plans. A paid plan is priced per user: no cap."""
    pytest.importorskip("othor_ee")  # the open core has no People
    from othor_ee.members import invites

    with _env(tmp_path) as env:
        signup(env)
        svc = env.app.state.services
        assert plans.user_cap(_company(env), svc.settings) == 1  # Scale 100, on its trial
        today = dt.date(2026, 12, 16)
        assert invites.users_limit(svc.settings, today, _company(env)) == 1
        tok = env.csrf(H + "/settings")
        r = env.client.post(
            H + "/settings/people/invite",
            data={"csrf": tok, "email": "leela@indigothread.example"},
            headers={"HX-Request": "true"},
        )
        assert r.status_code == 400
        text = _text(r.text)
        assert "The free trial is for one person. Buy a plan to add your team." in text
        assert 'href="/billing#choose">Buy a plan</a>' in r.text
        assert "The limit on people for this company is reached." not in text
        people = _text(env.client.get(H + "/people").text)
        assert "1 of 1 users on the free trial · Buy a plan to add your team" in people
        billing = _text(env.client.get(H + "/billing").text)
        assert "Every feature, 1 user, 1M AI tokens a month" in billing
        # bought: any number of users, every invitation goes out
        _set(env, plan="growth", plan_numbers=400, plan_until=None, trial_ends_at=None)
        assert plans.user_cap(_company(env), svc.settings) is None
        assert invites.users_limit(svc.settings, today, _company(env)) is None
        for i in range(3):
            r = env.client.post(
                H + "/settings/people/invite",
                data={"csrf": tok, "email": f"person{i}@indigothread.example"},
                headers={"HX-Request": "true"},
            )
            assert r.status_code == 200, _text(r.text)
        assert "users on" not in _text(env.client.get(H + "/people").text)
