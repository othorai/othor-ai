# SPDX-License-Identifier: Apache-2.0
"""Stripe billing, 0.60 (docs/plans/app-plans-billing.md section C), with Stripe replaced whole:
no test reaches the network. The webhook refuses a wrong signature and applies each event once;
a completed checkout sets the plan; a failed payment shows a banner, emails the super admin
once and moves the company to Free 7 days on; only the super admin starts a checkout; without
OTHOR_BILLING=stripe there is no Stripe route at all."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import html
import json
import re
import time
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from othor import plans
from othor.billing import events as bev
from othor.billing import stripe as sb
from othor.core.models import BillingEvent, BillingInvoice, Company, Event, Membership
from othor.core.tenancy import system_scope
from tests.web.conftest import ROOT, make_env, signup

# a Stripe price name (gitleaks reads "lookup_key": "<long name>" as a key)
SCALE_YEARLY_INR = "othor_scale_1000_yearly_inr"

H = "http://indigothread.othor.localhost"
HTTPS = "https://indigothread.othor.localhost"  # links made for Stripe (OTHOR_PUBLIC_SCHEME)
SECRET = "whsec_test_only"


class FakeStripe:
    """Stands in for othor.billing.stripe.Gateway; records what was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.sessions: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.price_rows: dict[str, dict[str, Any]] = {}
        self.rates: list[dict[str, Any]] = []
        self.fail = False

    def price_id(self, key: str) -> str | None:
        self.calls.append(("price_id", key))
        return f"price_{key}"

    def create_customer(self, params: dict[str, Any]) -> str:
        self.calls.append(("create_customer", params))
        return "cus_test1"

    def update_customer(self, cid: str, params: dict[str, Any]) -> None:
        self.calls.append(("update_customer", params))

    def checkout(self, params: dict[str, Any]) -> str:
        if self.fail:
            raise RuntimeError("sk_test_must_not_show")
        self.calls.append(("checkout", params))
        return "https://checkout.stripe.com/c/pay/cs_test_1"

    def session(self, sid: str) -> dict[str, Any]:
        return self.sessions.get(sid, {})

    def portal(self, customer: str, return_url: str) -> str:
        self.calls.append(("portal", (customer, return_url)))
        return "https://billing.stripe.com/p/session/test_1"

    def subscription(self, sub: str) -> dict[str, Any]:
        return {"id": sub, "default_payment_method": {"card": {"brand": "visa", "last4": "4242"}}}

    def cancel(self, sub: str) -> None:
        self.calls.append(("cancel", sub))

    def prices(self, keys: list[str]) -> dict[str, dict[str, Any]]:
        return {k: v for k, v in self.price_rows.items() if k in keys}

    def product(self, pid: str) -> dict[str, Any] | None:
        return self.products.get(pid)

    def create_product(self, params: dict[str, Any]) -> None:
        self.products[params["id"]] = {"name": params["name"], "active": True}

    def update_product(self, pid: str, params: dict[str, Any]) -> None:
        self.products[pid].update(params)

    def create_price(self, params: dict[str, Any]) -> str:
        self.price_rows[params["lookup_key"]] = params
        return "price_new"

    def tax_rates(self) -> list[dict[str, Any]]:
        return list(self.rates)

    def create_tax_rate(self, params: dict[str, Any]) -> str:
        rid = f"txr_{len(self.rates) + 1}"
        self.rates.append({**params, "id": rid})
        return rid


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeStripe:
    f = FakeStripe()
    monkeypatch.setattr(sb, "gateway", lambda _settings: f)
    return f


def _env(tmp: Path, **kw: Any) -> Any:
    base = {
        "signup": "open",
        "trial_days": 14,
        "support_email": "support@othor.ai",
        "billing": "stripe",
        "stripe_secret": "sk_test_only",
        "stripe_webhook_secret": SECRET,
        "stripe_gst_rate": "txr_gst18",
    }
    return make_env(tmp, **{**base, **kw})


def _text(page: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def _company(env: Any) -> Company:
    with env.app.state.services.sf() as s, system_scope("test"):
        return s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()


def _set(env: Any, **values: Any) -> None:
    with env.app.state.services.sf() as s, system_scope("test"):
        c = s.scalars(sa.select(Company).where(Company.slug == "indigothread")).one()
        for k, v in values.items():
            setattr(c, k, v)
        s.commit()


def _role(env: Any, role: str) -> None:
    with env.app.state.services.sf() as s, system_scope("test"):
        m = s.scalars(sa.select(Membership)).one()
        m.role = role
        m.scope = {"areas": []} if role == "member" else None
        s.commit()


def _sign(payload: bytes, secret: str = SECRET, at: int | None = None) -> str:
    t = at or int(time.time())
    mac = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}"


def _event(eid: str, kind: str, obj: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "id": eid,
            "object": "event",
            "type": kind,
            "api_version": sb.API_VERSION,
            "data": {"object": obj},
        }
    ).encode()


def _post(env: Any, payload: bytes, host: str = H, sig: str | None = None) -> Any:
    return env.client.post(
        host + "/billing/stripe",
        content=payload,
        headers={"Stripe-Signature": sig if sig is not None else _sign(payload)},
    )


def _completed(env: Any, eid: str = "evt_1", plan: str = "growth", group: int = 400) -> bytes:
    c = _company(env)
    return _event(
        eid,
        "checkout.session.completed",
        {
            "id": "cs_test_1",
            "object": "checkout.session",
            "customer": "cus_test1",
            "subscription": "sub_test1",
            "payment_status": "paid",
            "status": "complete",
            "client_reference_id": str(c.id),
            "metadata": {
                "company_id": str(c.id),
                "plan": plan,
                "group": str(group),
                "cycle": "yearly",
                "cur": "inr",
                "buyer": "x",
            },
        },
    )


def _events(env: Any, action: str) -> list[Event]:
    with env.app.state.services.sf() as s, system_scope("test"):
        return list(s.scalars(sa.select(Event).where(Event.action == action)))


def test_a_wrong_signature_is_refused_and_nothing_is_stored(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        payload = _completed(env)
        assert _post(env, payload, sig=_sign(payload, secret="whsec_other")).status_code == 400
        assert _post(env, payload, sig="").status_code == 400
        assert env.client.post(H + "/billing/stripe", content=payload).status_code == 400
        old = int(time.time()) - 3600  # a replay of an old delivery
        assert _post(env, payload, sig=_sign(payload, at=old)).status_code == 400
        with env.app.state.services.sf() as s, system_scope("test"):
            assert s.scalar(sa.select(sa.func.count()).select_from(BillingEvent)) == 0
        assert _company(env).plan == "scale"  # still the trial


def test_a_completed_checkout_sets_the_plan_once_even_when_replayed(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        payload = _completed(env)
        r = _post(env, payload)
        assert r.status_code == 200 and r.json() == {"result": "billing.subscribed"}
        assert _post(env, payload).json() == {"result": "already"}  # Stripe sent it again
        c = _company(env)
        assert (c.plan, c.plan_numbers, c.plan_cycle, c.plan_currency) == (
            "growth",
            400,
            "yearly",
            "inr",
        )
        assert c.trial_ends_at is None and c.plan_until is None
        assert (c.billing_customer_id, c.billing_subscription_id) == ("cus_test1", "sub_test1")
        assert (c.billing_card_brand, c.billing_card_last4) == ("visa", "4242")
        evs = _events(env, "billing.subscribed")
        assert len(evs) == 1 and evs[0].actor == "stripe"
        assert evs[0].before["plan"] == "scale" and evs[0].after["plan"] == "growth"
        page = _text(env.client.get(H + "/billing").text)
        assert "Growth 400 Yearly" in page and "Visa ending 4242" in page
        assert "₹1,00,000 a year + GST" in page and "Change on Stripe" in page


def test_the_webhook_answers_on_the_root_host(tmp_path: Path, fake: FakeStripe) -> None:
    """Stripe posts to othor.ai/billing/stripe: the company comes from the event, not the host."""
    with _env(tmp_path, public_site=True) as env:
        signup(env)
        payload = _completed(env, eid="evt_root")
        r = _post(env, payload, host=ROOT)
        assert r.status_code == 200, r.text
        assert r.json() == {"result": "billing.subscribed"}
        assert _company(env).plan == "growth"
        # an event naming no company we know is stored and ignored
        other = _event("evt_x", "invoice.paid", {"id": "in_x", "customer": "cus_unknown"})
        assert _post(env, other, host=ROOT).json() == {"result": "ignored"}


def test_the_super_admin_goes_to_checkout_with_gst_on_rupees(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path, invoice_gstin="TESTGSTIN", invoice_sac="998314") as env:
        signup(env)
        page = env.client.get(H + "/billing?size=400&cycle=yearly&cur=inr&pick=growth").text
        assert 'action="/billing/checkout"' in page and "Upgrade to Growth 400" in _text(page)
        tok = env.csrf(H + "/billing")
        data = {"csrf": tok, "plan": "growth", "size": "400", "cycle": "yearly", "cur": "inr"}
        r = env.client.post(
            H + "/billing/checkout",
            data=data,
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
        assert r.status_code == 200
        assert r.headers["HX-Redirect"] == "https://checkout.stripe.com/c/pay/cs_test_1"
        params = next(p for k, p in fake.calls if k == "checkout")
        assert ("price_id", "othor_growth_400_yearly_inr") in fake.calls
        assert params["mode"] == "subscription" and params["customer"] == "cus_test1"
        assert params["line_items"] == [
            {
                "price": "price_othor_growth_400_yearly_inr",
                "quantity": 1,
                "tax_rates": ["txr_gst18"],
            }
        ]
        assert params["tax_id_collection"] == {"enabled": True}
        assert "automatic_tax" not in params
        assert params["metadata"]["company_id"] == str(_company(env).id)
        assert params["metadata"]["plan"] == "growth" and params["metadata"]["group"] == "400"
        assert params["success_url"] == HTTPS + "/billing/done?session={CHECKOUT_SESSION_ID}"
        made = next(p for k, p in fake.calls if k == "create_customer")
        assert made["name"] == "Indigo Thread Co." and made["metadata"]["slug"] == "indigothread"
        assert made["invoice_settings"]["custom_fields"] == [
            {"name": "Supplier GSTIN", "value": "TESTGSTIN"},
            {"name": "SAC", "value": "998314"},
        ]
        assert _company(env).billing_customer_id == "cus_test1"
        ev = _events(env, "billing.checkout_started")
        assert len(ev) == 1 and ev[0].after["plan_numbers"] == 400
        # a plain form post follows a 303 to Stripe
        r = env.client.post(H + "/billing/checkout", data=data, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("https://checkout.stripe")
        # Stripe failing shows a calm line, never its own text
        fake.fail = True
        r = env.client.post(
            H + "/billing/checkout",
            data=data,
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
        assert r.status_code == 502 and "sk_test" not in r.text and "Stripe didn" in r.text


@pytest.mark.parametrize(("export", "want"), [("txr_export0", ["txr_export0"]), ("", None)])
def test_dollars_carry_the_export_rate_or_none(
    tmp_path: Path, fake: FakeStripe, export: str, want: list[str] | None
) -> None:
    with _env(tmp_path, stripe_export_rate=export) as env:
        signup(env)
        tok = env.csrf(H + "/billing")
        data = {"csrf": tok, "plan": "scale", "size": "100", "cycle": "monthly", "cur": "usd"}
        env.client.post(H + "/billing/checkout", data=data, follow_redirects=False)
        line = next(p for k, p in fake.calls if k == "checkout")["line_items"][0]
        assert line["price"] == "price_othor_scale_100_monthly_usd"
        assert line.get("tax_rates") == want


def test_an_admin_cannot_start_a_checkout_and_a_member_gets_a_404(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        tok = env.csrf(H + "/billing")
        data = {"csrf": tok, "plan": "growth", "size": "400", "cycle": "yearly", "cur": "inr"}
        _role(env, "admin")
        page = env.client.get(H + "/billing?size=400&pick=growth").text
        assert "/billing/checkout" not in page and "can change the plan" in _text(page)
        assert env.client.post(H + "/billing/checkout", data=data).status_code == 403
        assert env.client.post(H + "/billing/portal", data={"csrf": tok}).status_code == 403
        _role(env, "member")
        assert env.client.get(H + "/billing").status_code == 404
        assert env.client.post(H + "/billing/checkout", data=data).status_code == 404
        assert env.client.get(H + "/billing/done?session=cs_test_1").status_code == 404
        assert not [k for k, _ in fake.calls if k == "checkout"]


def test_a_paid_plan_changes_on_stripe_and_lists_its_invoices(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        _post(env, _completed(env))
        c = _company(env)
        inv = _event(
            "evt_inv",
            "invoice.paid",
            {
                "id": "in_1",
                "object": "invoice",
                "customer": "cus_test1",
                "currency": "inr",
                "total_excluding_tax": 10000000,
                "total": 11800000,
                "total_taxes": [{"amount": 1800000}],
                "invoice_pdf": "https://pay.stripe.com/invoice/x/pdf",
                "status_transitions": {
                    "paid_at": int(dt.datetime(2026, 12, 17, tzinfo=dt.UTC).timestamp())
                },
                "parent": {
                    "subscription_details": {
                        "subscription": "sub_test1",
                        "metadata": {"company_id": str(c.id)},
                    }
                },
            },
        )
        assert _post(env, inv).status_code == 200
        _post(env, inv)  # again: still one invoice
        with env.app.state.services.sf() as s, system_scope("test"):
            assert s.scalar(sa.select(sa.func.count()).select_from(BillingInvoice)) == 1
        page = env.client.get(H + "/billing").text
        text = _text(page)
        assert "Invoices" in text and "Growth 400 · yearly" in text
        assert "₹1,00,000 + GST ₹18,000" in text and "₹1,18,000" in text
        assert "https://pay.stripe.com/invoice/x/pdf" in page
        # the bar's button on a paid plan: Change on Stripe (the Customer Portal)
        part = env.client.get(H + "/billing?size=1000&pick=growth").text
        assert 'action="/billing/portal"' in part and "Change on Stripe" in _text(part)
        tok = env.csrf(H + "/billing")
        r = env.client.post(
            H + "/billing/portal", data={"csrf": tok}, headers={"HX-Request": "true"}
        )
        assert r.headers["HX-Redirect"] == "https://billing.stripe.com/p/session/test_1"
        assert fake.calls[-1] == ("portal", ("cus_test1", HTTPS + "/billing"))
        # a change made on Stripe's page comes back as a subscription update
        upd = _event(
            "evt_upd",
            "customer.subscription.updated",
            {
                "id": "sub_test1",
                "customer": "cus_test1",
                "status": "active",
                "items": {
                    "data": [
                        {
                            "price": {"lookup_key": SCALE_YEARLY_INR},
                            "current_period_end": 1829000000,
                        }
                    ]
                },
            },
        )
        assert _post(env, upd).json() == {"result": "billing.changed"}
        c = _company(env)
        assert (c.plan, c.plan_numbers) == ("scale", 1000) and c.billing_renews_at is not None
        # canceled on Stripe: Free at the end, nothing deleted
        gone = _event(
            "evt_del",
            "customer.subscription.deleted",
            {"id": "sub_test1", "customer": "cus_test1", "status": "canceled"},
        )
        assert _post(env, gone).json() == {"result": "billing.canceled"}
        c = _company(env)
        assert (c.plan, c.billing_subscription_id, c.deleted_at) == ("free", None, None)


def test_a_failed_payment_warns_then_moves_to_free_after_7_days(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        _post(env, _completed(env))
        failed = _event(
            "evt_fail",
            "invoice.payment_failed",
            {
                "id": "in_2",
                "customer": "cus_test1",
                "parent": {"subscription_details": {"subscription": "sub_test1"}},
            },
        )
        assert _post(env, failed).json() == {"result": "billing.payment_failed"}
        again = _event(
            "evt_fail2", "invoice.payment_failed", {"id": "in_2", "customer": "cus_test1"}
        )
        _post(env, again)  # Stripe's retry fails too: still one email
        mails = [m for m in env.relay.outbox if "didn't go through" in m.subject]
        assert len(mails) == 1 and mails[0].to == "uk@indigothread.example"
        assert "Update your card by 11 Nov to stay on Growth 400" in mails[0].text
        assert len(_events(env, "billing.payment_failed")) == 1
        home = _text(env.client.get(H + "/home").text)
        line = (
            "Your last payment didn’t go through · "
            "Update your card by 11 Nov to stay on Growth 400."
        )
        assert line in home
        assert line in _text(env.client.get(H + "/billing").text)
        svc = env.app.state.services
        env.clock.tick(days=6)
        assert bev.overdue(svc.sf, svc.settings, env.clock()) == 0
        env.clock.tick(days=1, minutes=1)
        assert bev.overdue(svc.sf, svc.settings, env.clock()) == 1
        c = _company(env)
        assert (c.plan, c.billing_failed_at, c.deleted_at) == ("free", None, None)
        assert ("cancel", "sub_test1") in fake.calls
        ev = _events(env, "billing.canceled")
        assert len(ev) == 1 and ev[0].actor == "stripe" and ev[0].before["plan"] == "growth"
        assert "didn’t go through" not in _text(env.client.get(H + "/home").text)
        # paid after all, before the week was out, clears the banner (a second company run)


def test_the_return_page_waits_in_place(tmp_path: Path, fake: FakeStripe) -> None:
    with _env(tmp_path) as env:
        signup(env)
        page = env.client.get(H + "/billing/done?session=cs_test_1").text
        assert "Waiting for Stripe to confirm your payment" in _text(page)
        assert 'hx-get="/billing/done?session=cs_test_1&amp;n=1"' in page
        fake.sessions["cs_test_1"] = {
            "metadata": {"company_id": str(_company(env).id)},
            "payment_status": "paid",
        }
        part = env.client.get(
            H + "/billing/done?session=cs_test_1&n=1", headers={"HX-Request": "true"}
        )
        assert "Payment received; switching your plan…" in _text(part.text)
        _post(env, _completed(env))
        done = _text(env.client.get(H + "/billing/done?session=cs_test_1&n=2").text)
        assert "You’re on Growth 400" in done and "Forecasts and the Weekly Digest" in done
        assert "Up to 10 users" in done


def test_without_stripe_there_is_no_stripe_route(tmp_path: Path) -> None:
    for mode in ("", "plans"):
        (tmp_path / (mode or "none")).mkdir()
        with _env(
            tmp_path / (mode or "none"), billing=mode, stripe_secret="", stripe_webhook_secret=""
        ) as env:
            paths = {getattr(r, "path", "") for r in env.app.routes}
            assert not paths & {
                "/billing/stripe",
                "/billing/checkout",
                "/billing/portal",
                "/billing/done",
            }
            r = env.client.post(H + "/billing/stripe", content=b"{}")
            assert r.status_code in (403, 404, 405)


def test_stripe_needs_both_secrets() -> None:
    from othor.core.config import Settings

    with pytest.raises(ValueError, match="OTHOR_STRIPE_SECRET") as e:
        Settings(_env_file=None, billing="stripe", stripe_secret="sk_test_secret_value")  # type: ignore[call-arg]
    assert "sk_test_secret_value" not in str(e.value)


def test_the_sync_makes_the_catalogue_from_the_plans_table() -> None:
    f = FakeStripe()
    dry = sb.sync(f, apply=False)
    assert "price Growth 400 · yearly · INR: ₹1,00,000 a year (create)" in dry
    assert "price Scale 100 · monthly · USD: $30 a month (create)" in dry
    assert "tax rate GST 18%: create" in dry and not f.products and not f.price_rows
    done = sb.sync(f, apply=True)
    assert len(f.price_rows) == len(plans.PAID) * len(plans.GROUPS) * 2 * 2 == 40
    assert f.products["othor_growth_1000"]["name"] == "Growth 1,000"
    assert f.price_rows["othor_growth_400_yearly_inr"]["unit_amount"] == 10_000_000
    assert any(x.startswith("tax rate GST 18%: txr_") for x in done)
    assert any(x.startswith("tax rate GST (export of services) 0%: txr_") for x in done)
    # again: every price kept (Stripe's prices as we made them)
    for k, p in f.price_rows.items():
        f.price_rows[k] = {**p, "recurring": p["recurring"]}
    again = sb.sync(f, apply=True)
    assert all("(kept)" in x for x in again if x.startswith(("price", "tax rate")))
    # without a key: the table alone
    table = sb.sync(None, apply=False)
    assert len(table) == 40 and all("sk_" not in x for x in table)


def test_lookup_keys_round_trip() -> None:
    assert sb.lookup_key("growth", 312, "yearly", "inr") == "othor_growth_400_yearly_inr"
    assert sb.parse_key("othor_scale_1000_monthly_usd") == ("scale", 1000, "monthly", "usd")
    assert sb.parse_key("othor_enterprise_100_monthly_usd") is None
    assert sb.parse_key("othor_growth_401_monthly_usd") is None
    assert sb.parse_key(None) is None


def test_the_gateway_goes_through_the_one_client_with_the_pinned_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real Gateway on a stand-in transport (no network): only api.stripe.com, the pinned
    API version, the key only in the Authorization header."""
    import httpx

    from othor.core.config import Settings

    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = {"object": "list", "data": [{"id": "price_1", "object": "price"}],
                "has_more": False, "url": "/v1/prices"}  # fmt: skip
        return httpx.Response(200, json=body)

    real = sb._http_client
    monkeypatch.setattr(sb, "_http_client", lambda: real(httpx.MockTransport(answer)))
    st = Settings(_env_file=None, stripe_secret="sk_test_only_here")  # type: ignore[call-arg]
    assert sb.Gateway(st).price_id("othor_growth_400_yearly_inr") == "price_1"
    (req,) = seen
    assert req.url.host == "api.stripe.com" and req.url.path == "/v1/prices"
    assert req.headers["Stripe-Version"] == sb.API_VERSION == "2025-12-15.clover"
    assert "sk_test_only_here" in req.headers["Authorization"]
    assert "sk_test_only_here" not in str(req.url)
