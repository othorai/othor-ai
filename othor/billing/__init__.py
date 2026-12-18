# SPDX-License-Identifier: Apache-2.0
"""Stripe billing (0.60; docs/plans/app-plans-billing.md, section C): only where
`OTHOR_BILLING=stripe` (othor.ai). A self-hosted install never loads it: no route, no call.

- `othor.billing.stripe`: the catalogue made from `othor.plans` (one price per plan × group ×
  cycle × currency, found by its lookup key), Checkout, the Customer Portal, the one client.
- `othor.billing.events`: the webhook: signature checked, each event applied once, the
  company's plan set from it, an audit event each; the 7-day fall to Free after a failed payment.

Stripe holds the card; we store its brand and last four digits as Stripe reports them, never a
card number.
"""

STRIPE = "stripe"


def on(settings: object) -> bool:
    """Payments through Stripe are on (`OTHOR_BILLING=stripe`)."""
    return getattr(settings, "billing", "") == STRIPE
