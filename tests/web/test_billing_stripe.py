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
        # per-user billing (23 Dec 2026): the subscription's one item, the portal configurations,
        # the next invoice, the idempotency keys seen, archived prices
        self.item: dict[str, Any] = {"id": "si_1", "quantity": 1, "price": {"id": "price_old"}}
        self.flows: list[Any] = []
        self.fail_flow = False
        self.change: list[dict[str, Any]] = []
        self.configs: list[dict[str, Any]] = [
            {"id": "bpc_1", "metadata": {"othor": sb.PORTAL_TAGS["monthly"]}},
            {"id": "bpc_year", "metadata": {"othor": sb.PORTAL_TAGS["yearly"]}},
        ]
        self.preview: dict[str, Any] = {"lines": {"data": []}}
        self.keys: set[str] = set()
        self.archived: list[str] = []
        self.fail_update = False
        self.sched: str | None = None  # the subscription's schedule, once one is made
        self.phases: list[dict[str, Any]] = []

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

    def portal(
        self, customer: str, return_url: str, configuration: str | None = None, flow: Any = None
    ) -> str:
        if flow is not None and self.fail_flow:
            raise RuntimeError("stripe: this change can't be confirmed directly")
        self.calls.append(("portal", (customer, return_url, configuration)))
        self.flows.append(flow)
        return "https://billing.stripe.com/p/session/test_1"

    def portal_configs(self) -> list[dict[str, Any]]:
        return list(self.configs)

    def create_portal_config(self, params: dict[str, Any]) -> str:
        self.calls.append(("create_portal_config", params))
        self.configs.append({"id": "bpc_new", **params})
        return "bpc_new"

    def update_portal_config(self, cid: str, params: dict[str, Any]) -> None:
        self.calls.append(("update_portal_config", (cid, params)))

    def subscription(self, sub: str) -> dict[str, Any]:
        return {
            "id": sub,
            "default_payment_method": {"card": {"brand": "visa", "last4": "4242"}},
            "items": {"data": [dict(self.item)]},
            "schedule": self.sched,
        }

    def create_schedule(self, sub: str, key: str) -> dict[str, Any]:
        self.calls.append(("create_schedule", (sub, key)))
        self.sched = "sub_sched_1"
        self.phases = [{"start_date": 1_766_000_000, "end_date": 1_768_600_000}]
        return {"id": self.sched, "phases": self.phases}

    def schedule(self, sid: str) -> dict[str, Any]:
        return {"id": sid, "phases": self.phases}

    def update_schedule(self, sid: str, params: dict[str, Any], key: str) -> None:
        self.calls.append(("update_schedule", (sid, params, key)))

    def release_schedule(self, sid: str, key: str) -> None:
        self.calls.append(("release_schedule", (sid, key)))
        self.sched = None

    def update_subscription(self, sub: str, params: dict[str, Any], key: str) -> dict[str, Any]:
        if self.fail_update:
            raise RuntimeError("stripe down")
        self.calls.append(("update_subscription", (sub, params, key)))
        if key not in self.keys:  # Stripe's idempotency: the same key is applied once
            self.keys.add(key)
            change = params["items"][0]
            if change.get("quantity") is not None:
                self.item["quantity"] = change["quantity"]
            if change.get("price"):
                self.item["price"] = {"id": change["price"]}
        return self.subscription(sub)

    def preview_invoice(self, customer: str, sub: str) -> dict[str, Any]:
        self.calls.append(("preview_invoice", (customer, sub)))
        return self.preview

    def preview_change(
        self, customer: str, sub: str, item: dict[str, Any], proration: str, at: int
    ) -> dict[str, Any]:
        self.calls.append(("preview_change", (item, proration)))
        return {
            "lines": {"data": [{**x, "period": {"start": at + x["after"]}} for x in self.change]}
        }

    def archive_price(self, price: str) -> None:
        self.archived.append(price)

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
        pid = f"price_new_{len(self.price_rows) + 1}"
        self.price_rows[params["lookup_key"]] = {**params, "id": pid}
        return pid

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
        # one user's price × the company's users (one after sign-up; owner, 23 Dec 2026)
        assert "₹10,000 a year + GST" in page and "Change on Stripe" in page


def _change(payload: bytes, eid: str, kind: str, **obj: Any) -> bytes:
    got = json.loads(payload)
    return _event(eid, kind, {**got["data"]["object"], **obj})


def test_a_plan_starts_when_the_money_arrives_not_before(tmp_path: Path, fake: FakeStripe) -> None:
    """0.61.13: a slow way to pay finishes Checkout unpaid. Nothing Stripe says until the payment
    clears starts the plan, or ends the trial, and one that fails changes nothing."""
    with _env(tmp_path) as env:
        signup(env)
        before = _company(env)
        done = _completed(env)
        key = sb.lookup_key("growth", 400, "yearly", "inr")
        sub = {
            "id": "sub_test1",
            "customer": "cus_test1",
            "metadata": {"company_id": str(before.id)},
            "items": {"data": [{"quantity": 3, "price": {"lookup_key": key}}]},
        }
        invoice = {"id": "in_1", "customer": "cus_test1", "subscription": "sub_test1"}
        waits = [
            _change(done, "e1", "checkout.session.completed", payment_status="unpaid"),
            _change(done, "e2", "checkout.session.completed", payment_status=None),
            _event("e3", "customer.subscription.created", {**sub, "status": "incomplete"}),
            _event("e4", "customer.subscription.updated", {**sub, "status": "active"}),
        ]
        fails = [
            _event("e5", "invoice.payment_failed", invoice),
            _change(done, "e6", "checkout.session.async_payment_failed", payment_status="unpaid"),
            _event("e7", "customer.subscription.updated", {**sub, "status": "incomplete_expired"}),
            _event("e8", "customer.subscription.deleted", {**sub, "status": "canceled"}),
        ]
        for payload in waits + fails:
            assert _post(env, payload).json()["result"] in ("waiting", "ignored")
            assert bev.snapshot(_company(env)) == bev.snapshot(before)
        assert not [m for m in env.relay.outbox if "didn't go through" in m.subject]
        # the same checkout, once the money is there
        paid = _change(done, "e9", "checkout.session.async_payment_succeeded")
        assert _post(env, paid).json() == {"result": "billing.subscribed"}
        c = _company(env)
        assert (c.plan, c.plan_numbers, c.billing_subscription_id) == ("growth", 400, "sub_test1")


def test_the_return_page_says_so_when_a_payment_takes_days(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        fake.sessions["cs_test_1"] = {
            "metadata": {"company_id": str(_company(env).id)},
            "payment_status": "unpaid",
            "status": "complete",
        }
        page = env.client.get(H + "/billing/done?session=cs_test_1").text
        assert "Your plan switches as soon as the payment clears" in _text(page)
        assert "Payment received" not in _text(page) and "n=1" not in page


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
                "quantity": 1,  # the company's users: one after sign-up (owner, 23 Dec 2026)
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
        # the bar's button on a paid plan names the change; Stripe's page confirms it
        part = env.client.get(H + "/billing?size=1000&pick=growth").text
        assert 'action="/billing/portal"' in part and "Upgrade to Growth 1,000" in _text(part)
        tok = env.csrf(H + "/billing")
        r = env.client.post(
            H + "/billing/portal", data={"csrf": tok}, headers={"HX-Request": "true"}
        )
        assert r.headers["HX-Redirect"] == "https://billing.stripe.com/p/session/test_1"
        # our portal configuration: plan and cycle changes only, never the quantity (23 Dec 2026)
        assert fake.calls[-1] == ("portal", ("cus_test1", HTTPS + "/billing", "bpc_year"))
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


def test_late_failure_for_a_paid_invoice_does_not_start_the_grace_period(
    tmp_path: Path, fake: FakeStripe
) -> None:
    with _env(tmp_path) as env:
        signup(env)
        _post(env, _completed(env))
        invoice = {"id": "in_1", "customer": "cus_test1", "subscription": "sub_test1"}
        paid = _event("evt_paid", "invoice.paid", {**invoice, "amount_paid": 500})
        failed = _event("evt_late", "invoice.payment_failed", invoice)
        assert _post(env, paid).status_code == 200
        assert _post(env, failed).json() == {"result": "ignored"}
        assert _post(env, failed).json() == {"result": "already"}
        assert _company(env).billing_failed_at is None
        assert not _events(env, "billing.payment_failed")
        assert not any("didn't go through" in m.subject for m in env.relay.outbox)

        svc = env.app.state.services
        env.clock.tick(days=8)
        assert bev.overdue(svc.sf, svc.settings, env.clock()) == 0
        assert _company(env).plan == "growth"
        assert ("cancel", "sub_test1") not in fake.calls

        # A different unpaid invoice on this subscription still starts the grace period.
        other = _event("evt_other", "invoice.payment_failed", {**invoice, "id": "in_2"})
        assert _post(env, other).json() == {"result": "billing.payment_failed"}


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
        assert "Any number of users, with members who see only their part" in done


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
    # a Stripe price is one user's (owner, 23 Dec 2026); a checkout's quantity is the users
    assert "price Growth 400 · yearly · INR: ₹10,000 a user a year (create)" in dry
    assert "price Scale 100 · monthly · USD: $7.50 a user a month (create)" in dry
    assert "price Growth 1,000 · monthly · USD: $12.50 a user a month (create)" in dry
    assert "tax rate GST 18%: create" in dry and not f.products and not f.price_rows
    done = sb.sync(f, apply=True)
    assert len(f.price_rows) == len(plans.PAID) * len(plans.GROUPS) * 2 * 2 == 40
    assert f.products["othor_growth_1000"]["name"] == "Growth 1,000"
    assert f.price_rows["othor_growth_400_yearly_inr"]["unit_amount"] == 1_000_000
    assert f.price_rows["othor_scale_1000_monthly_usd"]["unit_amount"] == 1_875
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


def test_a_checkout_is_for_the_companys_users() -> None:
    """Owner, 23 Dec 2026: a paid plan is priced per user; the Stripe price is one user's and the
    checkout's quantity is the company's users (any number, at least the super admin)."""
    from types import SimpleNamespace

    settings = SimpleNamespace(
        stripe_gst_rate="", stripe_export_rate="", instance_url=lambda slug, path: path
    )
    co = SimpleNamespace(id="c1", slug="indigothread")
    args = (settings, co, "cus_1", "price_1", "growth", 400, "monthly", "inr", "u1")
    assert sb.checkout_params(*args, users=7)["line_items"] == [{"price": "price_1", "quantity": 7}]
    assert sb.checkout_params(*args, users=0)["line_items"][0]["quantity"] == 1
    assert sb.Row("growth", 1000, "monthly", "usd").minor == 1_250


# --- seats on Stripe (owner, 23 Dec 2026: per-user billing, the Slack and Notion way) ----------


def _paying(env: Any, seats: int = 1, **kw: Any) -> None:
    """The company on Growth 400, monthly in rupees, through a Stripe subscription."""
    _set(
        env, plan="growth", plan_numbers=400, plan_cycle="monthly", plan_currency="inr",
        plan_until=None, trial_ends_at=None, billing_customer_id="cus_test1",
        billing_subscription_id="sub_test1", billing_seats=seats, **kw,
    )  # fmt: skip


def _add_people(env: Any, n: int) -> list[Any]:
    """n people more in the company (members, as an accepted invitation leaves them)."""
    from othor.core.models import AppUser

    c = _company(env)
    ids = []
    with env.app.state.services.sf() as s, system_scope("test"):
        for i in range(n):
            u = AppUser(email=f"person{i}@indigothread.example", name=f"Person {i}")
            s.add(u)
            s.flush()
            s.add(Membership(company_id=c.id, user_id=u.id, role="admin"))
            ids.append(u.id)
        s.commit()
    return ids


def test_a_checkout_is_for_the_people_now_with_no_quantity_box(
    tmp_path: Path, fake: FakeStripe
) -> None:
    """Checkout's quantity is the company's people, not adjustable: People is the only place
    users are managed."""
    with _env(tmp_path) as env:
        signup(env)
        _add_people(env, 2)  # three people
        tok = env.csrf(H + "/billing")
        data = {"csrf": tok, "plan": "growth", "size": "1000", "cycle": "monthly", "cur": "inr"}
        env.client.post(H + "/billing/checkout", data=data, follow_redirects=False)
        params = next(p for k, p in fake.calls if k == "checkout")
        line = params["line_items"][0]
        assert line["quantity"] == 3 and "adjustable_quantity" not in line
        assert params["metadata"]["users"] == "3"
        # nothing on Billing & plans asks for a number of users
        page = env.client.get(H + "/billing?size=1000&cycle=monthly&pick=growth").text
        assert 'name="users"' not in page and 'name="quantity"' not in page
        assert "3 users at ₹1,250 a user" in _text(page)
        # the completed checkout stores the users paid for
        _post(env, _completed(env, plan="growth", group=1000))
        c = _company(env)
        assert c.billing_seats is None  # this event's metadata has no users: the next update tells
        payload = json.loads(_completed(env, eid="evt_users", plan="growth", group=1000))
        payload["data"]["object"]["metadata"]["users"] = "3"
        _post(env, json.dumps(payload).encode())
        assert _company(env).billing_seats == 3


def test_someone_joining_or_leaving_changes_the_users_with_prorations(
    tmp_path: Path, fake: FakeStripe
) -> None:
    """Joining raises the quantity by one, leaving lowers it by one, each with Stripe's
    prorations (charged, or a credit, on the next invoice; never a cash refund); set, not added,
    with an idempotency key, so a retry is applied once; an event each (actor, before, after)."""
    from othor.billing import seats

    pytest.importorskip("othor_ee")  # the open core has no People
    from othor_ee.tests.test_members_web import LICENCE, _invite, _join, _key

    with _env(tmp_path, licence=_key(LICENCE)) as env:
        signup(env)
        _paying(env, seats=1)
        svc = env.app.state.services
        # a person joins through an invitation: 1 → 2
        _join(env, _invite(env, H))
        ups = [p for k, p in fake.calls if k == "update_subscription"]
        assert len(ups) == 1
        sub, params, once = ups[0]
        assert sub == "sub_test1" and once == "othor-seats-sub_test1-1-2-0"
        assert params == {
            "items": [{"id": "si_1", "quantity": 2}],
            "proration_behavior": "create_prorations",
        }
        assert _company(env).billing_seats == 2 and fake.item["quantity"] == 2
        ev = _events(env, "billing.seats")
        assert len(ev) == 1 and ev[0].before == {"seats": 1}
        assert ev[0].after == {"seats": 2, "why": "joined", "proration": "create_prorations"}
        joined = [e for e in _events(env, "member.joined")]
        assert str(ev[0].actor) == str(joined[0].actor)  # the person who joined
        # asked again (a retry): nothing more is sent, nothing more recorded
        c = _company(env)
        assert seats.changed(svc.sf, svc.settings, c.id, "othor", svc.clock(), "retry") == "same"
        assert len([k for k, _p in fake.calls if k == "update_subscription"]) == 1
        assert len(_events(env, "billing.seats")) == 1
        # the super admin removes them: 2 → 1, a credit on the next invoice
        uid = re.search(
            r"/settings/people/([0-9a-f-]{36})/remove", env.client.get(H + "/people").text
        )
        assert uid
        tok = env.csrf(H + "/settings")
        r = env.client.post(
            H + f"/settings/people/{uid.group(1)}/remove",
            data={"csrf": tok},
            headers={"HX-Request": "true"},
        )
        assert r.status_code == 200
        sub, params, key = [p for k, p in fake.calls if k == "update_subscription"][-1]
        assert params["items"][0]["quantity"] == 1 and key == "othor-seats-sub_test1-2-1-1"
        assert params["proration_behavior"] == "create_prorations"
        assert "refund" not in json.dumps(params)
        ev = _events(env, "billing.seats")
        assert len(ev) == 2 and ev[-1].before == {"seats": 2} and ev[-1].after["seats"] == 1
        assert ev[-1].after["why"] == "removed"


def test_a_change_stripe_missed_is_retried_by_the_worker(tmp_path: Path, fake: FakeStripe) -> None:
    from othor.billing import seats

    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=1)
        svc = env.app.state.services
        _add_people(env, 2)
        fake.fail_update = True
        c = _company(env)
        assert seats.changed(svc.sf, svc.settings, c.id, "x", svc.clock(), "joined") == "failed"
        assert _company(env).billing_seats == 1 and not _events(env, "billing.seats")
        fake.fail_update = False
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 1
        assert _company(env).billing_seats == 3 and fake.item["quantity"] == 3
        ev = _events(env, "billing.seats")
        assert len(ev) == 1 and ev[0].actor == "othor" and ev[0].after["why"] == "retry"
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 0  # in line: nothing to do


def test_the_webhook_stores_the_users_paid_for(tmp_path: Path, fake: FakeStripe) -> None:
    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=1)
        upd = _event(
            "evt_qty",
            "customer.subscription.updated",
            {
                "id": "sub_test1",
                "customer": "cus_test1",
                "status": "active",
                "items": {
                    "data": [
                        {
                            "quantity": 12,
                            "price": {
                                "lookup_key": sb.lookup_key("growth", 1000, "monthly", "inr")
                            },
                        }
                    ]
                },
            },
        )
        assert _post(env, upd).json() == {"result": "billing.changed"}
        c = _company(env)
        assert c.billing_seats == 12 and (c.plan, c.plan_numbers) == ("growth", 1000)
        ev = _events(env, "billing.changed")[-1]
        assert ev.before["seats"] == 1 and ev.after["seats"] == 12
        # Billing & plans: the users × one user's price, People to manage them
        page = env.client.get(H + "/billing").text
        assert "12 users × ₹1,250 = ₹15,000 a month + GST" in _text(page)
        assert "Any number of users, 2M AI tokens a month" in _text(page)  # a line starts capital
        assert '<a class="link-u" href="/people">Manage people</a>' in page


def test_billing_shows_users_added_since_the_last_invoice(tmp_path: Path, fake: FakeStripe) -> None:
    """From Stripe's next invoice: its proration lines, new quantities less old (11 → 12 → 13)."""
    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=13)

        def line(q: int, amount: int) -> dict[str, Any]:
            return {
                "quantity": q,
                "amount": amount,
                "parent": {"subscription_item_details": {"proration": True}},
            }

        fake.preview = {
            "lines": {
                "data": [
                    line(11, -50_000), line(12, 60_000), line(12, -40_000), line(13, 45_000),
                    {"quantity": 13, "amount": 1_625_000},  # the next period: not a proration
                ]
            }
        }  # fmt: skip
        text = _text(env.client.get(H + "/billing").text)
        assert "+2 users since your last invoice" in text
        assert ("preview_invoice", ("cus_test1", "sub_test1")) in fake.calls
        fake.preview = {"lines": {"data": []}}
        assert "since your last invoice" not in _text(env.client.get(H + "/billing").text)


def test_a_bigger_size_moves_to_its_price_with_the_users_unchanged(
    tmp_path: Path, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    from othor.billing import seats

    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=4)
        fake.item["quantity"] = 4
        svc = env.app.state.services
        monkeypatch.setattr(seats, "watched", lambda _s, _settings: 650)  # past 400
        assert (
            seats.tick(svc.sf, svc.settings, svc.clock()) == 2
        )  # the size, and seats 4 ≠ 1 person
        size = next(p for k, p in fake.calls if k == "update_subscription")
        _sub, params, key = size
        assert params == {
            "items": [
                {"id": "si_1", "price": "price_othor_growth_1000_monthly_inr", "quantity": 4}
            ],
            "proration_behavior": "create_prorations",
        }
        assert key == "-".join(("othor", "size", "sub_test1", "400", "1000", "0"))
        assert _company(env).plan_numbers == 1000
        ev = _events(env, "billing.resized")
        assert len(ev) == 1 and ev[0].actor == "othor" and ev[0].after["watched"] == 650
        assert ev[0].before["plan_numbers"] == 400 and ev[0].after["plan_numbers"] == 1000
        assert ev[0].after["when"] == "now" and ev[0].after["proration"] == "create_prorations"


def test_a_smaller_size_waits_for_the_renewal(
    tmp_path: Path, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner, 23 Dec 2026 (as Slack and Notion): a smaller size never mid-period; a Stripe
    subscription schedule switches the price at the next renewal, the quantity unchanged; undone
    if the count grows back first."""
    from othor.billing import seats

    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=1)
        fake.item.update({"quantity": 1, "price": {"id": "price_growth_400"}})
        svc = env.app.state.services
        monkeypatch.setattr(seats, "watched", lambda _s, _settings: 90)  # fits 100
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 1
        assert not [k for k, _p in fake.calls if k == "update_subscription"]  # nothing now
        sid, params, _key = next(p for k, p in fake.calls if k == "update_schedule")
        assert sid == "sub_sched_1" and params["end_behavior"] == "release"
        this, nxt = params["phases"]
        assert this == {
            "items": [{"price": "price_growth_400", "quantity": 1}],
            "start_date": 1_766_000_000,
            "end_date": 1_768_600_000,
        }
        assert nxt["items"] == [{"price": "price_othor_growth_100_monthly_inr", "quantity": 1}]
        assert nxt["proration_behavior"] == "none"
        assert _company(env).plan_numbers == 400  # until the renewal
        ev = _events(env, "billing.resized")
        assert len(ev) == 1 and ev[0].after["when"] == "period_end"
        assert (ev[0].after["from"], ev[0].after["to"]) == (400, 100)
        # asked again: already waiting, nothing sent
        n = len(fake.calls)
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 0 and len(fake.calls) == n
        # the count grows back before the renewal: the waiting change is dropped
        monkeypatch.setattr(seats, "watched", lambda _s, _settings: 350)
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 1
        assert any(k == "release_schedule" for k, _p in fake.calls[n:])
        ev = _events(env, "billing.resized")
        assert ev[-1].after["when"] == "cancelled" and _company(env).plan_numbers == 400
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 0  # in line again


def test_an_upgrade_with_12_users_says_what_it_adds_and_opens_at_the_change(
    tmp_path: Path, fake: FakeStripe
) -> None:
    """Owner, 24 Dec 2026: the button names the plan, the bar says what it adds to the next bill,
    and Stripe's page opens at confirming that change, the users unchanged."""
    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=12, billing_renews_at=dt.datetime(2026, 12, 4, tzinfo=dt.UTC))
        _set(env, plan_numbers=1000)
        _add_people(env, 11)
        fake.item.update({"quantity": 12, "price": {"id": "price_growth_1000"}})
        fake.change = [
            {"amount": -750_000, "after": 0},
            {"amount": 1_125_000, "after": 0},
            {"amount": 2_250_000, "after": 900_000},  # the next period's price: not this change
        ]
        page = env.client.get(H + "/billing?size=1000&cycle=monthly&pick=scale").text
        text = _text(page)
        assert "Upgrade to Scale 1,000" in text and "₹22,500 a month" in text
        assert "About ₹3,750 + GST more on your next bill, for the rest of this month" in text
        assert "ask in your own AI" in text  # the website's short card lines
        item, how = next(p for k, p in fake.calls if k == "preview_change")
        assert item["quantity"] == 12 and how == "create_prorations"
        form = {"plan": "scale", "size": "1000", "cycle": "monthly", "cur": "inr"}
        tok = env.csrf(H + "/billing")
        hx = {"HX-Request": "true"}
        r = env.client.post(H + "/billing/portal", data={"csrf": tok, **form}, headers=hx)
        assert r.headers["HX-Redirect"]
        flow = fake.flows[-1]
        assert flow["type"] == "subscription_update_confirm"
        assert flow["subscription_update_confirm"]["items"] == [
            {"id": "si_1", "price": "price_othor_scale_1000_monthly_inr", "quantity": 12}
        ]
        assert fake.calls[-1][1][2] == "bpc_1"  # a monthly plan's configuration
        # Stripe refuses to open at the change: its own page instead, never an error
        fake.fail_flow = True
        r = env.client.post(H + "/billing/portal", data={"csrf": tok, **form}, headers=hx)
        assert r.status_code == 200 and fake.flows[-1] is None
        # a cheaper plan waits for the renewal, and nothing is asked of Stripe
        n = len([k for k, _p in fake.calls if k == "preview_change"])
        less = _text(env.client.get(H + "/billing?size=400&cycle=monthly&pick=growth").text)
        assert "Change to Growth 400" in less and "Starts when your plan renews on" in less
        assert len([k for k, _p in fake.calls if k == "preview_change"]) == n
        # yearly is Stripe's page's to offer (owner, 24 Dec 2026): the app stays on the plan's cycle
        year = _text(env.client.get(H + "/billing?size=1000&cycle=yearly&pick=scale").text)
        assert "₹22,500 a month" in year and "switch to yearly there too" in year
        # the plan it has: nothing to change
        own = env.client.get(H + "/billing?pick=growth").text
        assert 'action="/billing/portal"' not in own.split('id="choose"')[1].split("</section>")[0]


def test_monthly_or_yearly_is_picked_on_stripes_page_and_read_back(
    tmp_path: Path, fake: FakeStripe
) -> None:
    """Owner, 24 Dec 2026: no Billing switch in the app; the payment page has it. The metadata was
    written before the buyer switched, so the plan is the subscription's own price."""
    with _env(tmp_path) as env:
        signup(env)
        page = env.client.get(H + "/billing?size=400&pick=growth").text
        text = _text(page)
        assert "Yearly ·" not in text and "₹1,000 a month" in text
        assert "Pay yearly and get 2 months free: switch on the payment page." in text
        assert 'name="cycle" value="monthly"' in page
        # metadata says monthly; the buyer switched to yearly on Stripe's page
        done = json.loads(_completed(env))
        done["data"]["object"]["metadata"]["cycle"] = "monthly"
        yearly = "othor_growth_400_yearly_inr"
        fake.item["price"] = {"id": "p", "lookup_key": yearly}
        fake.item["current_period_end"] = 1829000000
        assert _post(env, json.dumps(done).encode()).json() == {"result": "billing.subscribed"}
        c = _company(env)
        assert (c.plan, c.plan_numbers, c.plan_cycle) == ("growth", 400, "yearly")
        assert c.billing_renews_at is not None


def test_a_yearly_plan_charges_more_at_once_and_less_as_a_credit(
    tmp_path: Path, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner, 24 Dec 2026: a yearly plan's next invoice may be a year away, so an added user or a
    bigger size is invoiced at once; a removed user stays a credit on the next invoice."""
    from othor.billing import seats

    with _env(tmp_path) as env:
        signup(env)
        _paying(env, seats=1)
        _set(env, plan_cycle="yearly")
        fake.item["quantity"] = 1
        svc = env.app.state.services
        cid = _company(env).id
        ids = _add_people(env, 1)

        def last() -> Any:
            return [p for k, p in fake.calls if k == "update_subscription"][-1]

        assert seats.changed(svc.sf, svc.settings, cid, "othor", svc.clock(), "joined") == "set"
        assert last()[1]["proration_behavior"] == "always_invoice"
        assert _events(env, "billing.seats")[-1].after["proration"] == "always_invoice"
        with svc.sf() as s, system_scope("test"):
            s.execute(sa.delete(Membership).where(Membership.user_id == ids[0]))
            s.commit()
        assert seats.changed(svc.sf, svc.settings, cid, "othor", svc.clock(), "removed") == "set"
        assert last()[1]["proration_behavior"] == "create_prorations"
        # the same step again the same day is a new change to Stripe, not a repeat it skips
        _add_people_again(env, ids[0])
        assert seats.changed(svc.sf, svc.settings, cid, "othor", svc.clock(), "joined") == "set"
        assert fake.item["quantity"] == 2
        monkeypatch.setattr(seats, "watched", lambda _s, _settings: 650)
        assert seats.resize(svc.sf, svc.settings, cid, svc.clock()) == "resized"
        assert last()[1]["proration_behavior"] == "always_invoice"


def _add_people_again(env: Any, user_id: Any) -> None:
    c = _company(env)
    with env.app.state.services.sf() as s, system_scope("test"):
        s.add(Membership(company_id=c.id, user_id=user_id, role="admin"))
        s.commit()


def test_the_portal_never_changes_the_quantity(tmp_path: Path, fake: FakeStripe) -> None:
    p = sb.portal_params([{"product": "othor_growth_400", "prices": ["price_a"]}])
    upd = p["features"]["subscription_update"]
    assert upd["default_allowed_updates"] == ["price"] and "quantity" not in json.dumps(p)
    assert upd["proration_behavior"] == "create_prorations"
    # an upgrade at once; a downgrade or a shorter cycle at the end of the period (terms §7)
    assert upd["schedule_at_period_end"] == {
        "conditions": [{"type": "decreasing_item_amount"}, {"type": "shortening_interval"}]
    }
    with _env(tmp_path) as env:
        signup(env)
        _paying(env)
        fake.configs = []  # before the first sync: no configuration, so no portal
        tok = env.csrf(H + "/billing")
        r = env.client.post(
            H + "/billing/portal", data={"csrf": tok}, headers={"HX-Request": "true"}
        )
        assert r.status_code == 502 and not [k for k, _p in fake.calls if k == "portal"]


def test_the_sync_moves_the_keys_to_per_user_prices_and_archives_the_old() -> None:
    f = FakeStripe()
    f.configs = []
    key = sb.lookup_key("growth", 100, "monthly", "inr")
    f.price_rows[key] = {
        "id": "price_flat", "lookup_key": key, "unit_amount": 250_000, "currency": "inr",
        "recurring": {"interval": "month"},
    }  # fmt: skip
    dry = sb.sync(f, apply=False)
    assert (
        "price Growth 100 · monthly · INR: ₹500 a user a month "
        "(replace; archive the old ₹2,500 a month price)" in dry
    )
    assert (
        sum("(replace;" in x for x in dry) == 1
        and sum(x.startswith("price") and "(create)" in x for x in dry) == 39
    )
    assert "portal, monthly plans: plan and cycle changes only, no quantity changes (create)" in dry
    assert "portal, yearly plans: plan and cycle changes only, no quantity changes (create)" in dry
    assert not f.archived and len(f.price_rows) == 1  # a dry run writes nothing
    done = sb.sync(f, apply=True)
    assert f.archived == ["price_flat"]
    new = f.price_rows[key]
    assert new["unit_amount"] == 50_000 and new["transfer_lookup_key"] is True
    made = next(p for k, p in f.calls if k == "create_portal_config")
    assert made["features"]["subscription_update"]["default_allowed_updates"] == ["price"]
    assert len(made["features"]["subscription_update"]["products"]) == 10
    assert (
        "portal, yearly plans: plan and cycle changes only, no quantity changes: bpc_new (created)"
        in done
    )
    by_cycle = [
        p["features"]["subscription_update"]["proration_behavior"]
        for k, p in f.calls
        if k == "create_portal_config"
    ]
    assert by_cycle == ["create_prorations", "always_invoice"]
    again = sb.sync(f, apply=False)
    assert sum("(kept)" in x for x in again if x.startswith("price")) == 40
    assert (
        "portal, yearly plans: plan and cycle changes only, no quantity changes (update)" in again
    )


def test_self_hosted_never_touches_seats(tmp_path: Path, fake: FakeStripe) -> None:
    from othor.billing import seats

    with _env(tmp_path, billing="", stripe_secret="", stripe_webhook_secret="") as env:
        signup(env)
        svc = env.app.state.services
        c = _company(env)
        assert seats.changed(svc.sf, svc.settings, c.id, "x", svc.clock(), "joined") == "off"
        assert seats.tick(svc.sf, svc.settings, svc.clock()) == 0
        assert not fake.calls
