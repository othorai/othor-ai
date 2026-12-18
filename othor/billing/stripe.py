# SPDX-License-Identifier: Apache-2.0
"""Stripe: the catalogue made from `othor.plans`, Checkout, the Customer Portal (0.60).

Every price in Stripe is made from the one table (`plans.price`) by `othor admin stripe sync`:
one product per plan and group ("Growth 400", the name from `plans.name`) and one price per
cycle and currency, found by its lookup key `othor_<plan>_<group>_<cycle>_<cur>`. A checkout
looks the price up by that key, so Stripe can never charge an amount the table didn't make.

Tax (owner, 17 Dec 2026): Stripe Tax isn't offered to a business based in India, so two tax
rates made by the sync are passed on the line item: GST 18% on rupee checkouts
(`OTHOR_STRIPE_GST_RATE`) and, when set, a 0% export rate on dollar checkouts
(`OTHOR_STRIPE_EXPORT_RATE`). The buyer's GSTIN is collected by Checkout; our GSTIN and SAC code
go on every invoice as custom fields (`OTHOR_INVOICE_GSTIN`, `OTHOR_INVOICE_SAC`).

The secret key is read from settings at the call and handed to Stripe's client only; it is never
logged, printed or put in an error. Calls go through the one outbound client
(`othor.core.http.outbound_client`), which lets only api.stripe.com through.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from othor import plans

API_VERSION = "2025-12-15.clover"  # the webhook endpoint's version (owner, 17 Dec 2026)
HOST = "api.stripe.com"
CYCLES = ("monthly", "yearly")
CURS = ("inr", "usd")
INTERVAL = {"monthly": "month", "yearly": "year"}
GST = {"display_name": "GST", "percentage": 18, "inclusive": False, "jurisdiction": "IN"}
EXPORT = {
    "display_name": "GST (export of services)",
    "percentage": 0,
    "inclusive": False,
    "jurisdiction": "IN",
}


def lookup_key(plan: str, group: int, cycle: str, cur: str) -> str:
    """`othor_growth_400_yearly_inr`."""
    return f"othor_{plan}_{plans.group(group)}_{cycle}_{cur}"


def parse_key(key: str | None) -> tuple[str, int, str, str] | None:
    """A lookup key back to (plan, group, cycle, cur); None when it isn't one of ours."""
    parts = (key or "").split("_")
    if len(parts) != 5 or parts[0] != "othor":
        return None
    _o, plan, group, cycle, cur = parts
    if plan not in plans.PAID or cycle not in CYCLES or cur not in CURS or not group.isdigit():
        return None
    if int(group) not in plans.GROUPS:
        return None
    return plan, int(group), cycle, cur


def product_id(plan: str, group: int) -> str:
    """Our own product id in Stripe (Stripe takes one on create), so a sync finds it again."""
    return f"othor_{plan}_{plans.group(group)}"


@dataclass(frozen=True)
class Row:
    """One price of the catalogue, made from the plans table."""

    plan: str
    group: int
    cycle: str
    cur: str

    @property
    def key(self) -> str:
        return lookup_key(self.plan, self.group, self.cycle, self.cur)

    @property
    def name(self) -> str:
        return plans.name(self.plan, self.group)

    @property
    def amount(self) -> Decimal:
        return plans.price(self.plan, self.group, self.cur, self.cycle)

    @property
    def minor(self) -> int:
        """In the currency's smallest unit (paise, cents), as Stripe takes it."""
        return int(self.amount * 100)

    @property
    def nickname(self) -> str:
        return f"{self.name} · {self.cycle} · {plans.CURRENCY[self.cur]}"


def catalogue() -> Iterator[Row]:
    for plan in plans.PAID:
        for group in plans.GROUPS:
            for cycle in CYCLES:
                for cur in CURS:
                    yield Row(plan, group, cycle, cur)


def tax_rates_for(settings: Any, cur: str) -> list[str]:
    """The tax rate ids a checkout's line carries: GST on rupees; the export rate (if set) on
    dollars; none otherwise."""
    rate = settings.stripe_gst_rate if cur == "inr" else settings.stripe_export_rate
    return [rate] if rate else []


def invoice_fields(settings: Any) -> list[dict[str, str]]:
    """Our GSTIN and SAC code on every invoice, when the owner has set them."""
    out = []
    if settings.invoice_gstin:
        out.append({"name": "Supplier GSTIN", "value": settings.invoice_gstin})
    if settings.invoice_sac:
        out.append({"name": "SAC", "value": settings.invoice_sac})
    return out


# --- the client --------------------------------------------------------------------------------


def _http_client(transport: Any = None) -> Any:
    """Stripe's HTTP client, sending through the one outbound client (api.stripe.com only)."""
    import stripe as stripe_lib

    from othor.core.http import outbound_client

    class Allowlisted(stripe_lib.HTTPClient):
        name = "othor"

        def __init__(self) -> None:
            super().__init__()
            self._ours = outbound_client(transport, also=frozenset({HOST}), timeout=30.0)

        def request(
            self, method: str, url: str, headers: Any, post_data: Any = None, **_kw: Any
        ) -> Any:
            try:
                r = self._ours.request(method, url, headers=headers, content=post_data or None)
            except Exception as e:
                raise stripe_lib.APIConnectionError(  # type: ignore[no-untyped-call]
                    f"Stripe couldn't be reached ({type(e).__name__})", should_retry=True
                ) from None
            return r.content, r.status_code, r.headers

        def close(self) -> None:
            self._ours.close()

    return Allowlisted()


def _plain(obj: Any) -> dict[str, Any]:
    to = getattr(obj, "to_dict", None)
    return dict(to() if callable(to) else obj)


class Gateway:
    """The calls Othor AI makes to Stripe, each returning plain dicts. Tests replace it whole
    (`othor.billing.stripe.gateway`), so no test reaches the network."""

    def __init__(self, settings: Any) -> None:
        import stripe as stripe_lib

        self._c = stripe_lib.StripeClient(
            settings.stripe_secret.get_secret_value(),
            stripe_version=API_VERSION,
            http_client=_http_client(),
            max_network_retries=2,
        )

    # checkout and portal
    def price_id(self, key: str) -> str | None:
        got = self._c.v1.prices.list(params={"lookup_keys": [key], "active": True, "limit": 1})
        return got.data[0].id if got.data else None

    def create_customer(self, params: dict[str, Any]) -> str:
        return str(self._c.v1.customers.create(params=params).id)  # type: ignore[arg-type]

    def update_customer(self, cid: str, params: dict[str, Any]) -> None:
        self._c.v1.customers.update(cid, params=params)  # type: ignore[arg-type]

    def checkout(self, params: dict[str, Any]) -> str:
        return str(self._c.v1.checkout.sessions.create(params=params).url)  # type: ignore[arg-type]

    def session(self, sid: str) -> dict[str, Any]:
        return _plain(self._c.v1.checkout.sessions.retrieve(sid))

    def portal(self, customer: str, return_url: str) -> str:
        params = {"customer": customer, "return_url": return_url}
        return str(self._c.v1.billing_portal.sessions.create(params=params).url)  # type: ignore[arg-type]

    def subscription(self, sub: str) -> dict[str, Any]:
        params = {"expand": ["default_payment_method"]}
        return _plain(self._c.v1.subscriptions.retrieve(sub, params=params))  # type: ignore[arg-type]

    def cancel(self, sub: str) -> None:
        self._c.v1.subscriptions.cancel(sub)

    # the catalogue (othor admin stripe sync)
    def prices(self, keys: list[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for i in range(0, len(keys), 10):  # Stripe takes ten lookup keys a call
            params = {"lookup_keys": keys[i : i + 10], "active": True, "limit": 100}
            for p in self._c.v1.prices.list(params=params).data:  # type: ignore[arg-type]
                out[str(p.lookup_key)] = _plain(p)
        return out

    def product(self, pid: str) -> dict[str, Any] | None:
        import stripe as stripe_lib

        try:
            return _plain(self._c.v1.products.retrieve(pid))
        except stripe_lib.InvalidRequestError:
            return None

    def create_product(self, params: dict[str, Any]) -> None:
        self._c.v1.products.create(params=params)  # type: ignore[arg-type]

    def update_product(self, pid: str, params: dict[str, Any]) -> None:
        self._c.v1.products.update(pid, params=params)  # type: ignore[arg-type]

    def create_price(self, params: dict[str, Any]) -> str:
        return str(self._c.v1.prices.create(params=params).id)  # type: ignore[arg-type]

    def tax_rates(self) -> list[dict[str, Any]]:
        got = self._c.v1.tax_rates.list(params={"active": True, "limit": 100})
        return [_plain(r) for r in got.data]

    def create_tax_rate(self, params: dict[str, Any]) -> str:
        return str(self._c.v1.tax_rates.create(params=params).id)  # type: ignore[arg-type]


def gateway(settings: Any) -> Gateway:
    """The Stripe gateway for this install (tests replace this function)."""
    return Gateway(settings)


# --- what the app asks of Stripe ---------------------------------------------------------------


def ensure_customer(gw: Any, settings: Any, company: Any, email: str, name: str) -> str:
    """The Stripe customer is the company: made once (its id kept on the company), our invoice
    fields brought up to date on every checkout."""
    fields = invoice_fields(settings)
    meta = {"company_id": str(company.id), "slug": company.slug}
    if company.billing_customer_id:
        if fields:
            gw.update_customer(
                company.billing_customer_id, {"invoice_settings": {"custom_fields": fields}}
            )
        return str(company.billing_customer_id)
    params: dict[str, Any] = {
        "name": company.name,
        "email": email,
        "metadata": meta,
        "preferred_locales": ["en-IN" if company.currency == "INR" else "en"],
    }
    if fields:
        params["invoice_settings"] = {"custom_fields": fields}
    cid = str(gw.create_customer(params))
    company.billing_customer_id = cid
    return cid


def checkout_params(
    settings: Any, company: Any, customer: str, price: str, plan: str, group: int, cycle: str,
    cur: str, buyer: str,
) -> dict[str, Any]:  # fmt: skip
    """A Checkout session in subscription mode for one price, back to /billing/done."""
    meta = {
        "company_id": str(company.id),
        "plan": plan,
        "group": str(plans.group(group)),
        "cycle": cycle,
        "cur": cur,
        "buyer": buyer,
    }
    line: dict[str, Any] = {"price": price, "quantity": 1}
    rates = tax_rates_for(settings, cur)
    if rates:
        line["tax_rates"] = rates
    done = settings.instance_url(company.slug, "/billing/done")
    return {
        "mode": "subscription",
        "customer": customer,
        "client_reference_id": str(company.id),
        "line_items": [line],
        "metadata": meta,
        "subscription_data": {"metadata": meta},
        # Stripe fills {CHECKOUT_SESSION_ID} itself; it must reach it unencoded
        "success_url": done + "?session={CHECKOUT_SESSION_ID}",
        "cancel_url": settings.instance_url(company.slug, "/billing"),
        "tax_id_collection": {"enabled": True},  # the buyer's GSTIN on the invoice
        "customer_update": {"name": "auto", "address": "auto"},
        "billing_address_collection": "required",
    }


def sync(gw: Any | None, apply: bool) -> list[str]:
    """`othor admin stripe sync`: every paid plan × group × cycle × currency as a product and a
    price, and the two tax rates. Lines of names and amounts only. Without `apply` nothing is
    written; without a gateway (no key) the catalogue alone is listed."""
    out: list[str] = []
    rows = list(catalogue())
    have = gw.prices([r.key for r in rows]) if gw is not None else {}
    seen: set[str] = set()
    for r in rows:
        pid = product_id(r.plan, r.group)
        money = plans.money(r.amount, r.cur) + (" a year" if r.cycle == "yearly" else " a month")
        if gw is not None and pid not in seen:
            seen.add(pid)
            prod = gw.product(pid)
            if prod is None:
                out.append(f"product {r.name}: create")
                if apply:
                    gw.create_product(
                        {"id": pid, "name": r.name, "metadata": {"plan": r.plan, "group": r.group}}
                    )
            elif prod.get("name") != r.name or not prod.get("active", True):
                out.append(f"product {r.name}: update")
                if apply:
                    gw.update_product(pid, {"name": r.name, "active": True})
        got = have.get(r.key)
        same = got is not None and (
            got.get("unit_amount") == r.minor
            and str(got.get("currency", "")).lower() == r.cur
            and (got.get("recurring") or {}).get("interval") == INTERVAL[r.cycle]
        )
        if gw is None:
            out.append(f"price {r.nickname}: {money}")
            continue
        if same:
            out.append(f"price {r.nickname}: {money} (kept)")
            continue
        out.append(f"price {r.nickname}: {money} ({'replace' if got else 'create'})")
        if apply:
            gw.create_price(
                {
                    "product": pid,
                    "currency": r.cur,
                    "unit_amount": r.minor,
                    "recurring": {"interval": INTERVAL[r.cycle]},
                    "lookup_key": r.key,
                    "transfer_lookup_key": bool(got),
                    "nickname": r.nickname,
                    "tax_behavior": "exclusive",
                    "metadata": {"plan": r.plan, "group": r.group, "cycle": r.cycle},
                }
            )
    if gw is not None:
        rates = gw.tax_rates()
        for want in (GST, EXPORT):
            found = next(
                (
                    t
                    for t in rates
                    if t.get("display_name") == want["display_name"]
                    and Decimal(str(t.get("percentage"))) == Decimal(str(want["percentage"]))
                    and t.get("inclusive") is False
                ),
                None,
            )
            label = f"tax rate {want['display_name']} {want['percentage']}%"
            if found is not None:
                out.append(f"{label}: {found.get('id')} (kept)")
            elif apply:
                out.append(f"{label}: {gw.create_tax_rate(dict(want))} (created)")
            else:
                out.append(f"{label}: create")
    return out
