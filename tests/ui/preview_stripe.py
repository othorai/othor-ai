# SPDX-License-Identifier: Apache-2.0
"""Preview (0.60, 17 Dec 2026): Billing & plans with Stripe, Stripe replaced (no network).
Run by hand:

    .venv/bin/python -m pytest tests/ui/preview_stripe.py -s -p no:cacheprovider -o addopts=""

Writes ~/Desktop/othor-preview/stripe-0600/: the trial with Upgrade (the plans open), a paid
plan with its card and invoices, a failed payment's banner on Billing & plans and Home, and
/billing/done waiting and done; desktop and phone."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from othor.billing import stripe as sb
from tests.ui.preview_v032_chat13_bm24 import _serve
from tests.web.conftest import signup
from tests.web.test_billing_stripe import (
    FakeStripe,
    _company,
    _completed,
    _env,
    _event,
    _post,
    _set,
)

OUT = Path.home() / "Desktop" / "othor-preview" / "stripe-0600"


def test_preview_stripe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from playwright.sync_api import sync_playwright

    fake = FakeStripe()
    monkeypatch.setattr(sb, "gateway", lambda _settings: fake)
    OUT.mkdir(parents=True, exist_ok=True)
    with _env(tmp_path) as env:
        signup(env)
        first = _company(env)
        trial = {
            "plan": "scale", "plan_numbers": 100, "plan_cycle": None, "plan_currency": None,
            "plan_until": first.plan_until, "trial_ends_at": first.trial_ends_at,
            "billing_subscription_id": None, "billing_customer_id": None,
            "billing_failed_at": None,
        }  # fmt: skip
        paid = {
            "plan": "growth", "plan_numbers": 400, "plan_cycle": "yearly", "plan_currency": "inr",
            "plan_until": None, "trial_ends_at": None, "billing_subscription_id": "sub_test1",
            "billing_customer_id": "cus_test1",
        }  # fmt: skip
        with _serve(env.app, env.client) as (app, cookies), sync_playwright() as pw:
            br = pw.chromium.launch(args=["--host-resolver-rules=MAP *.localhost 127.0.0.1"])
            for width, tag in ((1440, ""), (390, "-phone")):
                ctx = br.new_context(
                    viewport={"width": width, "height": 900}, device_scale_factor=2
                )
                ctx.add_cookies(cookies)  # type: ignore[arg-type]
                pg = ctx.new_page()
                errors: list[str] = []
                pg.on("pageerror", lambda e, errors=errors: errors.append(str(e)))

                def shot(
                    name: str, url: str, full: bool = True, tag: str = tag, pg: Any = pg
                ) -> None:
                    pg.goto(app + url, wait_until="networkidle")
                    pg.screenshot(path=str(OUT / f"{name}{tag}.png"), full_page=full)

                # 1. the trial, the plans open on Growth 400 with the bar's Upgrade
                _set(env, **trial)
                shot("01-trial-upgrade", "/billing?size=400&cycle=yearly&cur=inr&pick=growth")
                # 2. /billing/done, waiting for Stripe (the session not yet paid)
                fake.sessions.pop("cs_test_1", None)
                shot("02-done-waiting", "/billing/done?session=cs_test_1", full=False)
                # 3. paid, the webhook late
                fake.sessions["cs_test_1"] = {
                    "metadata": {"company_id": str(_company(env).id)},
                    "payment_status": "paid",
                }
                shot("03-done-received", "/billing/done?session=cs_test_1&n=5", full=False)
                # 4. the webhook arrives: You're on Growth 400
                if not tag:
                    _post(env, _completed(env))
                    at = int(dt.datetime(2026, 11, 4, tzinfo=dt.UTC).timestamp())
                    _post(
                        env,
                        _event(
                            "evt_inv_p",
                            "invoice.paid",
                            {
                                "id": "in_p1",
                                "customer": "cus_test1",
                                "currency": "inr",
                                "total_excluding_tax": 10000000,
                                "total": 11800000,
                                "total_taxes": [{"amount": 1800000}],
                                "invoice_pdf": "https://pay.stripe.com/invoice/test/pdf",
                                "status_transitions": {"paid_at": at},
                            },
                        ),
                    )
                    _set(env, billing_renews_at=dt.datetime(2027, 11, 4, tzinfo=dt.UTC))
                else:
                    _set(env, **paid)
                shot("04-done-on-growth", "/billing/done?session=cs_test_1&n=6", full=False)
                # 5. a paid plan: card row, Change on Stripe, Invoices
                _set(env, billing_failed_at=None)
                shot("05-paid-card-invoices", "/billing")
                # 6. a failed payment: the banner on Billing & plans and on Home
                _set(env, billing_failed_at=dt.datetime(2026, 11, 4, 9, tzinfo=dt.UTC))
                shot("06-failed-billing", "/billing", full=False)
                shot("07-failed-home", "/home", full=False)
                _set(env, billing_failed_at=None)
                assert not errors, errors
                ctx.close()
            br.close()
