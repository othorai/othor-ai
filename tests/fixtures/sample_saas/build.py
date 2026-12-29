# SPDX-License-Identifier: Apache-2.0
"""Lamp Software's full timeline, 1 Jan 2024 – 31 Mar 2027, from one seed
(docs/plans/sample-saas.md).

Built once per seed for the whole horizon, then cut as of a date (`generate.render`): what the
sources hold on a night is a prefix of the same timeline, so every night agrees with the one
before (the prefix rule, as Sunny Oak's). The answer key's stories (S1–S11), its traps and its
later events (F1–F6) are planted here, each with its dates in one place (`EVENTS`).

The flow, as in the business: leads come in by source, some become opportunities, some of those
are won, and each win is a new account on a plan with its seats. Accounts are billed every month
(enterprise contracts monthly, a twelfth of the year), pay by card, bank transfer or wire, grow or
shrink their seats, and some cancel. They use the product week by week and open support tickets,
which their plan's support desk answers. Finance books revenue, billings, hosting, payroll and
marketing in its ledger; People keeps team-level counts.
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pandas as pd

from tests.fixtures.sample_saas import company as co

D = dt.date
DAY = dt.timedelta(days=1)
CRM_START = D(2023, 7, 1)  # the CRM's history starts half a year before billing's

# --- the answer key's dates (docs/plans/sample-saas.md) ---------------------------------------
EVENTS = {
    # S1: a broad-match paid-search campaign brings more leads, far fewer good ones; stopped (F5)
    "paid_search_broad": (D(2026, 9, 14), D(2027, 1, 3)),
    # S6: the EMEA Starter price rise ($29 → $34 a seat), announced 3 Aug, in force at each
    # account's renewal from 5 Oct (two months' notice)
    "emea_price_rise": D(2026, 10, 5),
    # S7: APAC card charges through a new payment provider fail far more often; fixed (F4)
    "apac_card_provider": (D(2026, 10, 5), D(2027, 1, 10)),
    # S8: enterprise invoices from 31 Aug are paid about 12 days later than a year before
    "enterprise_slow_pay": D(2026, 8, 31),
    # S2: two enterprise account executives leave in August; from 1 Sep enterprise leads become
    # opportunities far less often, so the pipeline for Q1 2027 thins; two join on 11 Jan (F6)
    "sales_leavers": (D(2026, 8, 10), D(2026, 8, 24)),
    "enterprise_thin": (D(2026, 9, 1), D(2027, 1, 10)),
    "sales_hires": (D(2027, 1, 11), D(2027, 1, 18)),
    # S9: the Team desk loses five people; three join from 7 Dec (F1)
    "team_desk_leavers": (D(2026, 8, 17), D(2026, 8, 31)),
    "team_desk_hires": (D(2026, 12, 7), D(2026, 12, 14), D(2027, 1, 4)),
    # S5: Halvard Freight's seat use falls 45% from the week of 12 Oct (a division stops using
    # it), seven weeks before the golden night; it renews on 9 Feb
    # at 40% fewer seats (F3)
    "quiet_account": D(2026, 10, 12),
    # S10: the invoice run ran twice on 17 Nov (a data problem); the copies voided 3 Dec (F2)
    "duplicate_invoices": D(2026, 11, 17),
    "duplicates_voided": D(2026, 12, 3),
}
DUPLICATE_ID_OFFSET = 5_000_000
GROWTH = 0.13  # leads a year
QUARTER_END_DAYS = 14  # S3: bookings bunch in each quarter's last two weeks (normal)
# lead sources: share of leads, share that becomes an opportunity, hours to first touch (median)
SOURCES = {
    "Paid search": (0.34, 0.32, 3.0),
    "Organic search": (0.22, 0.28, 4.0),
    "Outbound": (0.16, 0.20, 0.2),
    "Webinars": (0.12, 0.30, 6.0),
    "Partner referrals": (0.09, 0.55, 2.0),
    "Events": (0.07, 0.36, 8.0),
}
PAID_BROAD_VOLUME = 1.35  # S1: more paid-search leads …
PAID_BROAD_RATE = 0.11  # … far fewer of them become opportunities
ENTERPRISE_THIN = 0.3  # S2: fewer enterprise opportunities while two sellers are missing
LEADS_A_DAY = 26.0  # weekdays, mid-2023
LEAD_SEGMENT = (0.828, 0.16, 0.012)
WIN_RATE = {"SMB": 0.155, "Mid-market": 0.125, "Enterprise": 0.09}
CYCLE_DAYS = {"SMB": 16, "Mid-market": 48, "Enterprise": 115}
# monthly cancel chance at the monthly renewal; enterprise: a year's, at the annual renewal
CHURN = {"Starter": 0.026, "Team": 0.018, "Mid-market": 0.006, "Enterprise": 0.04}
EMEA_STARTER_CHURN_AFTER = 0.075  # S6: more than doubles after the price rise
STARTER_PRICE_EMEA_AFTER = 34.0
# seats: (chance a month of more seats, share added, chance of fewer, share removed)
SEAT_MOVES = {
    "Starter": (0.06, 0.18, 0.05, 0.15),
    "Team": (0.07, 0.16, 0.05, 0.12),
    "Mid-market": (0.22, 0.13, 0.06, 0.075),  # S11: net retention about 118%
    "Enterprise": (0.25, 0.08, 0.05, 0.06),  # a quarter, at the true-up
}
CARD_FAIL = 0.045
APAC_CARD_FAIL = 0.45  # S7: the new provider declines a whole card network
APAC_RETRY_OK = 0.45
RETRY_DAYS = (3, 7)
RETRY_OK = 0.65
WIRE_DAYS = (36.0, 3.0)  # enterprise: days to pay, mean and spread
WIRE_DAYS_SLOW = (48.0, 3.5)  # S8
# support: tickets a week per account (enterprise: per 100 seats), hours to first reply (median)
TICKETS = {"Starter": 0.06, "Team": 0.10, "Mid-market": 0.21, "Enterprise": 0.12}
FIRST_REPLY_HOURS = {"Self-serve desk": 5.0, "Team desk": 2.4, "Enterprise desk": 0.9}
SOLVE_HOURS = {"Self-serve desk": 30.0, "Team desk": 20.0, "Enterprise desk": 14.0}
SURVEY_SHARE = 0.6
SURVEY_DAYS = 14  # the satisfaction survey goes out two weeks after a ticket is solved
TEAM_DESK_LOAD_POWER = 2.3  # the Team desk's replies slow as its people leave (S4, S9)
TEAM_DESK_LAG_DAYS = 21  # … three weeks after (the backlog builds first)
COST_PER_HEAD = {
    "Sales": 150_000, "Customer success": 120_000, "Self-serve desk": 78_000,
    "Team desk": 82_000, "Enterprise desk": 105_000, "Engineering": 185_000,
    "Product and design": 165_000, "Marketing": 130_000, "Services": 125_000,
    "Finance and admin": 115_000,
}  # fmt: skip
MARKETING_A_WEEK = {"Paid search": 42_000.0, "Webinars": 9_000.0, "Events": 14_000.0,
                    "Partner referrals": 6_000.0}  # fmt: skip


@dataclass
class Account:
    code: str
    name: str
    segment: str
    plan: str
    region: str
    country: str
    created: D
    seats: int
    price: float  # a seat a month
    key: str = co.OTHER_ACCOUNTS
    retainer: float = 0.0  # services a month (enterprise)
    cancelled: D | None = None
    from_opportunity: int | None = None


@dataclass
class Timeline:
    seed: int
    accounts: list[Account]
    leads: pd.DataFrame
    opportunities: pd.DataFrame
    movements: pd.DataFrame
    invoices: pd.DataFrame
    payments: pd.DataFrame
    usage: pd.DataFrame
    tickets: pd.DataFrame
    teams: pd.DataFrame
    ledger: pd.DataFrame
    notes: list[str] = field(default_factory=list)


def _between(d: D, span: tuple[D, D]) -> bool:
    return span[0] <= d <= span[1]


def _add_months(d: D, n: int, day: int) -> D:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return D(y, m, min(day, calendar.monthrange(y, m)[1]))


def _quarter_end(d: D) -> D:
    m = ((d.month - 1) // 3 + 1) * 3
    return D(d.year, m, calendar.monthrange(d.year, m)[1])


def _weekday(d: D) -> D:
    while d.weekday() >= 5:
        d += DAY
    return d


# --- the CRM: leads and opportunities ------------------------------------------------------
def _leads(rng: np.random.Generator) -> pd.DataFrame:
    days = pd.date_range(CRM_START, co.END, freq="D")
    rows = []
    names = list(SOURCES)
    for d in days:
        day = d.date()
        years = (day - CRM_START).days / 365.25
        base = LEADS_A_DAY * (1 + GROWTH) ** years * (1.0 if day.weekday() < 5 else 0.18)
        for src in names:
            share, rate, touch = SOURCES[src]
            lam = base * share
            broad = src == "Paid search" and _between(day, EVENTS["paid_search_broad"])
            if broad:
                lam *= PAID_BROAD_VOLUME
            for _ in range(rng.poisson(lam)):
                seg = co.SEGMENTS[rng.choice(3, p=LEAD_SEGMENT)]
                region = co.REGIONS[rng.choice(3, p=co.REGION_MIX[seg])]
                p = PAID_BROAD_RATE if broad else rate
                if seg == "Enterprise" and _between(day, EVENTS["enterprise_thin"]):
                    p *= ENTERPRISE_THIN  # S2
                opp = rng.random() < p
                hours = float(np.round(touch * np.exp(0.7 * rng.standard_normal()), 2))
                rows.append((day, src, seg, region, opp, hours, float(rng.uniform(7, 19))))
    df = pd.DataFrame(
        rows,
        columns=["day", "source", "segment", "region", "opp", "touch_hours", "hour"],
    )
    df["lead_id"] = np.arange(len(df)) + 200001
    return df


def _opportunities(
    leads: pd.DataFrame, rng: np.random.Generator
) -> tuple[pd.DataFrame, list[Account]]:
    """New-business opportunities from leads; each win becomes an account on its closed day."""
    rows, accounts = [], []
    n_acct = 0
    for lead in leads[leads["opp"]].itertuples(index=False):
        created = lead.day + dt.timedelta(days=int(rng.integers(0, 7)))
        seg = lead.segment
        cycle = max(3, int(rng.normal(CYCLE_DAYS[seg], CYCLE_DAYS[seg] * 0.35)))
        close = created + dt.timedelta(days=cycle)
        # S3: deals bunch in a quarter's last two weeks (pulled in to make the quarter)
        qe = _quarter_end(close)
        if (qe - close).days < 40 and rng.random() < 0.45:
            close = qe - dt.timedelta(days=int(rng.integers(0, QUARTER_END_DAYS)))
        close = max(close, created + dt.timedelta(days=2))
        won = rng.random() < WIN_RATE[seg]
        if seg == "SMB":
            plan = "Starter" if rng.random() < 0.68 else "Team"
            seats = int(np.clip(np.round(rng.lognormal(np.log(10), 0.45)), 2, 40))
            price = co.PLANS[plan]
        elif seg == "Mid-market":
            plan = "Team"
            seats = int(np.clip(np.round(rng.lognormal(np.log(18), 0.35)), 10, 80))
            price = co.PLANS[plan]
        else:
            plan = "Enterprise"
            seats = int(np.clip(np.round(rng.lognormal(np.log(380), 0.5)), 120, 1300))
            price = float(np.round(rng.uniform(34, 46), 2))
        amount = round(seats * price * 12, 2)
        if plan == "Enterprise":
            amount = float(np.clip(amount, 60_000, 600_000))
        acct = None
        if won:
            n_acct += 1
            acct = f"A{2000 + n_acct:04d}"
        rows.append(
            {
                "lead_id": lead.lead_id,
                "created": created,
                "close": close,
                "won": won,
                "segment": seg,
                "region": lead.region,
                "source": lead.source,
                "amount": amount,
                "account": acct,
                "kind": "New business",
            }
        )
        if won:
            country = _country(rng, lead.region)
            accounts.append(
                Account(acct, "", seg, plan, lead.region, country, close, seats, price,
                        from_opportunity=len(rows) - 1)
            )  # fmt: skip
    return pd.DataFrame(rows), accounts


def _country(rng: np.random.Generator, region: str) -> str:
    names, weights = zip(*co.COUNTRIES[region], strict=True)
    return str(names[rng.choice(len(names), p=np.array(weights) / sum(weights))])


def _base_accounts(rng: np.random.Generator) -> list[Account]:
    """The accounts already paying before the CRM's history: the key accounts and the rest."""
    out = []
    for code, name, region, country, seats, price, start in co.KEY_ACCOUNTS:
        out.append(Account(code, name, "Enterprise", "Enterprise", region, country, start, seats,
                           price, key=name, retainer=float(rng.uniform(9000, 16000))))  # fmt: skip
    counts = {"SMB": 600, "Mid-market": 215, "Enterprise": 21}
    n = 8
    for seg, k in counts.items():
        for _ in range(k):
            n += 1
            region = co.REGIONS[rng.choice(3, p=co.REGION_MIX[seg])]
            created = CRM_START - dt.timedelta(days=int(rng.integers(20, 1800)))
            if seg == "SMB":
                plan = "Starter" if rng.random() < 0.68 else "Team"
                seats = int(np.clip(np.round(rng.lognormal(np.log(11), 0.45)), 2, 40))
                price = co.PLANS[plan]
            elif seg == "Mid-market":
                plan = "Team"
                seats = int(np.clip(np.round(rng.lognormal(np.log(19), 0.35)), 10, 80))
                price = co.PLANS[plan]
            else:
                plan = "Enterprise"
                seats = int(np.clip(np.round(rng.lognormal(np.log(350), 0.4)), 150, 1100))
                price = float(np.round(rng.uniform(34, 46), 2))
            retainer = 0.0
            if seg == "Enterprise" and rng.random() < 0.6:
                retainer = float(rng.uniform(9000, 17000))
            out.append(Account(f"A{n:04d}", "", seg, plan, region, _country(rng, region),
                               created, seats, price, retainer=retainer))  # fmt: skip
    return out


# --- billing: each account's months --------------------------------------------------------
@dataclass
class _Books:
    movements: list[tuple] = field(default_factory=list)
    invoices: list[tuple] = field(default_factory=list)
    seats: dict[str, list[tuple[D, int]]] = field(default_factory=dict)


def _life(a: Account, rng: np.random.Generator, books: _Books) -> None:
    """One account from its first day to the end: seat moves, price change, cancel, invoices."""
    plan_key = "Mid-market" if a.segment == "Mid-market" else a.plan
    seats, price = a.seats, a.price
    mrr = round(seats * price, 2)
    books.movements.append((a.created, a.code, "New", mrr, seats))
    books.seats[a.code] = [(a.created, seats)]
    anchor = min(a.created.day, 28)
    start = max(a.created, CRM_START)
    n = 0
    while True:
        n += 1
        c = _add_months(a.created, n, anchor)
        if c > co.END:
            break
        if c < start:
            continue
        months = n
        # enterprise: a cancel only at the annual renewal, seat true-ups each quarter
        if a.plan == "Enterprise":
            renewal = months % 12 == 0
            if renewal and a.key == co.OTHER_ACCOUNTS and rng.random() < CHURN["Enterprise"]:
                books.movements.append((c, a.code, "Churn", -mrr, -seats))
                a.cancelled = c
                break
            if a.code == co.QUIET_ACCOUNT and c == co.QUIET_RENEWAL:  # F3
                new = int(round(seats * 0.6))  # noqa: RUF046
                books.movements.append((c, a.code, "Contraction", round((new - seats) * price, 2),
                                        new - seats))  # fmt: skip
                seats, mrr = new, round(new * price, 2)
                books.seats[a.code].append((c, seats))
            elif months % 3 == 0 and a.code != co.QUIET_ACCOUNT:
                up, up_by, down, down_by = SEAT_MOVES["Enterprise"]
                u = rng.random()
                delta = 0
                if u < up:
                    delta = max(1, int(round(seats * rng.uniform(0.3, 1.7) * up_by)))  # noqa: RUF046
                elif u < up + down:
                    delta = -max(1, int(round(seats * rng.uniform(0.3, 1.7) * down_by)))  # noqa: RUF046
                if delta:
                    kind = "Expansion" if delta > 0 else "Contraction"
                    books.movements.append((c, a.code, kind, round(delta * price, 2), delta))
                    seats += delta
                    mrr = round(seats * price, 2)
                    books.seats[a.code].append((c, seats))
        else:
            h = CHURN[plan_key]
            if a.plan == "Starter" and a.region == "EMEA" and c >= EVENTS["emea_price_rise"]:
                h = EMEA_STARTER_CHURN_AFTER  # S6
            if rng.random() < h:
                books.movements.append((c, a.code, "Churn", -mrr, -seats))
                a.cancelled = c
                break
            if (
                a.plan == "Starter"
                and a.region == "EMEA"
                and c >= EVENTS["emea_price_rise"]
                and price < STARTER_PRICE_EMEA_AFTER
            ):
                books.movements.append(
                    (
                        c,
                        a.code,
                        "Price change",
                        round(seats * (STARTER_PRICE_EMEA_AFTER - price), 2),
                        0,
                    )
                )
                price = STARTER_PRICE_EMEA_AFTER  # fmt: skip
                mrr = round(seats * price, 2)
            up, up_by, down, down_by = SEAT_MOVES[plan_key]
            u = rng.random()
            delta = 0
            if u < up:
                delta = max(1, int(round(seats * rng.uniform(0.3, 1.7) * up_by)))  # noqa: RUF046
            elif u < up + down and seats > 1:
                delta = -min(seats - 1, max(1, int(round(seats * rng.uniform(0.3, 1.7) * down_by))))  # noqa: RUF046
            if delta:
                kind = "Expansion" if delta > 0 else "Contraction"
                books.movements.append((c, a.code, kind, round(delta * price, 2), delta))
                seats += delta
                mrr = round(seats * price, 2)
                books.seats[a.code].append((c, seats))
        if c >= co.START:
            books.invoices.append((c, a.code, "Subscription", mrr))
            if a.retainer:
                books.invoices.append((c, a.code, "Services", round(a.retainer, 2)))
    # implementation services for a new mid-market or enterprise account
    if a.created >= co.START and a.segment != "SMB":
        if a.segment == "Mid-market":
            books.invoices.append((a.created + 14 * DAY, a.code, "Services",
                                   round(float(rng.uniform(5000, 12000)), 2)))  # fmt: skip
        else:
            total = float(rng.uniform(60_000, 150_000))
            for k in range(3):
                d = a.created + (14 + 30 * k) * DAY
                if a.cancelled is None or d < a.cancelled:
                    books.invoices.append((d, a.code, "Services", round(total / 3, 2)))


# --- the whole timeline --------------------------------------------------------------------
@lru_cache(maxsize=2)
def timeline(seed: int = co.SEED) -> Timeline:
    ss = np.random.SeedSequence(seed)
    r_leads, r_opps, r_acct, r_life, r_pay, r_use, r_tix, r_team, r_led = (
        np.random.default_rng(s) for s in ss.spawn(9)
    )
    leads = _leads(r_leads)
    opps, won = _opportunities(leads, r_opps)
    accounts = _base_accounts(r_acct) + won
    # enterprise wins pay for services each month as about half the base does
    for a in won:
        if a.plan == "Enterprise" and r_acct.random() < 0.5:
            a.retainer = float(r_acct.uniform(8000, 16000))
    _name_accounts(accounts)
    books = _Books()
    for a in accounts:
        _life(a, r_life, books)
    # renewals of enterprise contracts, in the CRM (the quiet account's is S5's date)
    opps = _with_renewals(opps, accounts, books)
    movements = pd.DataFrame(books.movements, columns=["day", "account", "kind", "mrr", "seats"])
    movements = movements.sort_values(["day", "account"], kind="stable").reset_index(drop=True)
    invoices = _invoices(books, accounts, r_pay)
    invoices, payments = _payments(invoices, accounts, r_pay)
    usage = _usage(accounts, books, r_use)
    teams = _teams(r_team)
    tickets = _tickets(accounts, teams, r_tix)
    ledger = _ledger(accounts, movements, invoices, teams, r_led)
    by_code = {a.code: a for a in accounts}
    opps["opportunity_name"] = [_opp_name(r, by_code) for r in opps.itertuples(index=False)]
    return Timeline(seed, accounts, leads, opps, movements, invoices, payments, usage, tickets,
                    teams, ledger)  # fmt: skip


def _name_accounts(accounts: list[Account]) -> None:
    seen = {a.name for a in accounts if a.name}
    i = 0
    for a in accounts:
        if a.name:
            continue
        name = co.company_name(i)
        while name in seen:
            i += 1
            name = co.company_name(i)
        a.name = name
        seen.add(name)
        i += 1


def _opp_name(r, by_code: dict[str, Account]) -> str:
    if r.kind == "Renewal":
        return f"{by_code[r.account].name} renewal"
    if isinstance(r.account, str):
        return f"{by_code[r.account].name} new business"
    return f"Prospect {r.lead_id} new business"


def _with_renewals(opps: pd.DataFrame, accounts: list[Account], books: _Books) -> pd.DataFrame:
    """Each enterprise contract's renewal: opened 120 days before, closed on the renewal day."""
    rows = []
    for a in accounts:
        if a.plan != "Enterprise":
            continue
        y = 1
        while True:
            day = _add_months(a.created, 12 * y, min(a.created.day, 28))
            y += 1
            if day > co.END:
                break
            if day < co.START or (a.cancelled and day > a.cancelled):
                continue
            seats = (
                max(s for d, s in books.seats[a.code] if d <= day - 120 * DAY)
                if any(d <= day - 120 * DAY for d, _ in books.seats[a.code])
                else a.seats
            )
            rows.append(
                {
                    "lead_id": None,
                    "created": day - 120 * DAY,
                    "close": day,
                    "won": a.cancelled != day,
                    "segment": "Enterprise",
                    "region": a.region,
                    "source": "Existing customer",
                    "amount": round(seats * a.price * 12, 2),
                    "account": a.code,
                    "kind": "Renewal",
                }
            )
    out = pd.concat([opps, pd.DataFrame(rows)], ignore_index=True)
    out = out.sort_values(["created", "close", "account"], kind="stable", na_position="last")
    out = out.reset_index(drop=True)
    out["opportunity_id"] = np.arange(len(out)) + 60001
    return out


def _invoices(books: _Books, accounts: list[Account], rng: np.random.Generator) -> pd.DataFrame:
    inv = pd.DataFrame(books.invoices, columns=["day", "account", "kind", "amount"])
    inv = inv[(inv["day"] >= co.START) & (inv["day"] <= co.END)]
    inv = inv.sort_values(["day", "account", "kind"], kind="stable").reset_index(drop=True)
    inv["invoice_id"] = np.arange(len(inv)) + 100001
    inv["invoice_no"] = [f"INV-{i:07d}" for i in range(400001, 400001 + len(inv))]
    seg = {a.code: a.segment for a in accounts}
    inv["segment"] = inv["account"].map(seg)
    inv["duplicate"] = False
    return inv


def _payments(
    inv: pd.DataFrame, accounts: list[Account], rng: np.random.Generator
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """How each invoice is paid: by card (with retries), bank transfer or wire."""
    acct = {a.code: a for a in accounts}
    rows = []
    paid_on, method_of = [], []
    for r in inv.itertuples(index=False):
        a = acct[r.account]
        day = r.day
        if a.segment == "Enterprise":
            method = "Wire"
        elif a.segment == "Mid-market":
            method = "Card" if (int(a.code[1:]) * 7) % 20 < 11 else "Bank transfer"
        else:
            method = "Card"
        method_of.append(method)
        if method == "Card":
            fail = CARD_FAIL
            if a.region == "APAC" and _between(day, EVENTS["apac_card_provider"]):
                fail = APAC_CARD_FAIL  # S7
            when, ok = day, rng.random() >= fail
            rows.append((when, r.invoice_id, r.account, r.amount, method, ok))
            for extra in RETRY_DAYS:
                if ok:
                    break
                when = day + extra * DAY
                ok = rng.random() < (APAC_RETRY_OK if fail == APAC_CARD_FAIL else RETRY_OK)
                rows.append((when, r.invoice_id, r.account, r.amount, method, ok))
            paid_on.append(when if ok else None)
        elif method == "Bank transfer":
            d = day + int(round(rng.normal(28, 4))) * DAY  # noqa: RUF046
            rows.append((d, r.invoice_id, r.account, r.amount, method, True))
            paid_on.append(d)
        else:
            mean, sd = WIRE_DAYS_SLOW if day >= EVENTS["enterprise_slow_pay"] else WIRE_DAYS
            d = _weekday(day + max(10, int(round(rng.normal(mean, sd)))) * DAY)  # noqa: RUF046
            rows.append((d, r.invoice_id, r.account, r.amount, method, True))
            paid_on.append(d)
    inv = inv.copy()
    inv["method"] = method_of
    inv["paid"] = paid_on
    inv["due"] = [
        d + (0 if m == "Card" else 30) * DAY for d, m in zip(inv["day"], method_of, strict=True)
    ]
    # S10: on 17 Nov the invoice run ran twice: every subscription invoice of the day again,
    # under new numbers, never paid (voided on 3 Dec, F2)
    dup = inv[(inv["day"] == EVENTS["duplicate_invoices"]) & (inv["kind"] == "Subscription")].copy()
    dup["invoice_id"] = dup["invoice_id"] + DUPLICATE_ID_OFFSET
    dup["invoice_no"] = dup["invoice_no"].str.replace("INV-", "INV-R", regex=False)
    dup["paid"] = None
    dup["duplicate"] = True
    inv = pd.concat([inv, dup], ignore_index=True)
    inv = inv.sort_values(["day", "invoice_id"], kind="stable").reset_index(drop=True)
    pay = pd.DataFrame(rows, columns=["day", "invoice_id", "account", "amount", "method", "ok"])
    pay = pay.sort_values(["day", "invoice_id"], kind="stable").reset_index(drop=True)
    pay["payment_id"] = np.arange(len(pay)) + 700001
    return inv, pay


def _seats_on(books: _Books, code: str, days: np.ndarray) -> np.ndarray:
    steps = books.seats[code]
    when = np.array([np.datetime64(d) for d, _ in steps])
    vals = np.array([s for _, s in steps])
    i = np.searchsorted(when, days, side="right") - 1
    return np.where(i >= 0, vals[np.maximum(i, 0)], 0)


def _usage(accounts: list[Account], books: _Books, rng: np.random.Generator) -> pd.DataFrame:
    """Each paying account's week: seats bought, seats used, active people (counts only)."""
    mondays = pd.date_range(co.START, co.END, freq="W-MON").to_numpy().astype("datetime64[D]")
    q0 = np.datetime64(EVENTS["quiet_account"])
    frames = []
    for a in accounts:
        last = np.datetime64(a.cancelled) if a.cancelled else np.datetime64(co.END + DAY)
        weeks = mondays[(mondays >= np.datetime64(a.created)) & (mondays < last)]
        if not len(weeks):
            continue
        bought = _seats_on(books, a.code, weeks)
        base = float(np.clip(rng.beta(16, 4.5), 0.5, 0.97))
        u = base + rng.normal(0, 0.025, len(weeks))
        if a.code == co.QUIET_ACCOUNT:  # S5: from 82% of its seats in use to 45%
            u = np.where(weeks >= q0, 0.45, 0.82) + rng.normal(0, 0.01, len(weeks))
            after = weeks >= np.datetime64(co.QUIET_RENEWAL)
            u = np.where(after, 0.45 / 0.6 + rng.normal(0, 0.01, len(weeks)), u)
        used = np.minimum(bought, np.round(bought * np.clip(u, 0.05, 1.0))).astype(int)
        active = np.maximum(0, np.round(used * rng.uniform(0.88, 0.97, len(weeks)))).astype(int)
        frames.append(
            pd.DataFrame(
                {"week": weeks, "account": a.code, "bought": bought, "used": used, "active": active}
            )
        )
    out = pd.concat(frames, ignore_index=True)
    return out.sort_values(["week", "account"], kind="stable").reset_index(drop=True)


def _teams(rng: np.random.Generator) -> pd.DataFrame:
    """Team-level counts by week: headcount, joiners, leavers, open roles. Never a person."""
    mondays = pd.date_range(co.START, co.END, freq="W-MON")
    rows = []
    lv0, _lv1 = EVENTS["team_desk_leavers"]
    leaver_weeks = {D(2026, 8, 17): 1, D(2026, 8, 24): 2, D(2026, 8, 31): 2}  # S9
    hires = set(EVENTS["team_desk_hires"])
    for team, (dept, size0, size1) in co.TEAMS.items():
        hc = size0
        span = (co.GOLDEN - co.START).days
        for w in mondays:
            day = w.date()
            target = size0 + (size1 - size0) * min(1.0, (day - co.START).days / span)
            if day > co.GOLDEN:
                target = size1 + (day - co.GOLDEN).days / 365 * size1 * 0.08
            leavers = int(rng.poisson(hc * 0.11 / 52))
            joiners = 0
            if team == "Team desk" and day >= lv0:
                leavers = leaver_weeks.get(day, 0)  # S9
                joiners = 1 if day in hires else 0  # F1
            elif team == "Sales" and day >= EVENTS["sales_leavers"][0]:
                leavers = 1 if day in EVENTS["sales_leavers"] else 0  # S2
                joiners = 1 if day in EVENTS["sales_hires"] else 0  # F6
                if day > EVENTS["sales_hires"][-1]:
                    gap = target - hc
                    joiners = 1 if gap > 0.6 and rng.random() < 0.55 else 0
            else:
                gap = target - (hc - leavers)
                if gap > 0.6 and rng.random() < 0.55:
                    joiners = 1 if gap < 2.5 else 2
            hc = hc - leavers + joiners
            open_roles = max(0, int(np.ceil(target - hc)))
            if team == "Team desk" and day >= lv0:
                open_roles = max(0, 18 - hc)
            rows.append((day, team, dept, hc, joiners, leavers, open_roles))
    return pd.DataFrame(
        rows,
        columns=["week", "team", "department", "headcount", "joiners", "leavers", "open_roles"],
    )


def _desk_factor(teams: pd.DataFrame) -> dict[str, pd.Series]:
    """How much slower each desk replies, by day: the Team desk by its headcount three weeks
    before (S4, S9), against its normal 18."""
    out = {}
    for desk in co.DESKS.values():
        t = teams[teams["team"] == desk].set_index("week")["headcount"]
        t.index = pd.to_datetime(t.index)
        daily = t.reindex(pd.date_range(co.START, co.END, freq="D"), method="ffill").bfill()
        if desk == "Team desk":
            # only the planted loss slows it (S9): once the last of the five has gone, the
            # backlog tips over three weeks later; each hire after brings it back a step (F1)
            f = (18.0 / daily.clip(lower=10)).clip(lower=1.0) ** TEAM_DESK_LOAD_POWER
            tip = pd.Timestamp(EVENTS["team_desk_leavers"][1] + TEAM_DESK_LAG_DAYS * DAY)
            out[desk] = f.where(f.index >= tip, 1.0)
        else:
            out[desk] = pd.Series(1.0, index=daily.index)
    return out


def _tickets(
    accounts: list[Account], teams: pd.DataFrame, rng: np.random.Generator
) -> pd.DataFrame:
    """Support tickets: opened by an account, answered by its plan's desk, solved, and for some a
    satisfaction score (1–5) from the survey two weeks after."""
    days = pd.date_range(co.START, co.END, freq="D")
    d64 = days.to_numpy().astype("datetime64[D]")
    wd = days.day_of_week.to_numpy()
    week_shock = rng.standard_normal(len(days) // 7 + 2)
    load = np.exp(0.06 * week_shock[np.arange(len(days)) // 7])  # busy and quiet weeks
    factor = _desk_factor(teams)
    frames = []
    for a in accounts:
        key = "Mid-market" if a.segment == "Mid-market" else a.plan
        last = np.datetime64(a.cancelled) if a.cancelled else np.datetime64(co.END + DAY)
        alive = (d64 >= np.datetime64(a.created)) & (d64 < last)
        if not alive.any():
            continue
        per_week = TICKETS[key] * (a.seats / 100 if a.plan == "Enterprise" else 1.0)
        lam = per_week / 5.4 * np.where(wd < 5, 1.0, 0.2) * alive
        n = rng.poisson(lam)
        idx = np.repeat(np.arange(len(days)), n)
        if not len(idx):
            continue
        frames.append(pd.DataFrame({"i": idx, "account": a.code, "plan": a.plan}))
    t = pd.concat(frames, ignore_index=True).sort_values(["i", "account"], kind="stable")
    t = t.reset_index(drop=True)
    m = len(t)
    desk = t["plan"].map(co.DESKS).to_numpy()
    opened = pd.to_datetime(d64[t["i"].to_numpy()]) + pd.to_timedelta(
        rng.uniform(7.5, 19.5, m), unit="h"
    )
    f = np.ones(m)
    for k, s in factor.items():
        sel = desk == k
        f[sel] = s.to_numpy()[t["i"].to_numpy()[sel]]
    lo = load[t["i"].to_numpy()]
    base = np.array([FIRST_REPLY_HOURS[x] for x in desk])
    reply_h = base * f * lo * np.exp(0.5 * rng.standard_normal(m) - 0.125)
    solve_h = (
        np.array([SOLVE_HOURS[x] for x in desk])
        * f**1.2
        * lo
        * np.exp(0.8 * rng.standard_normal(m))
    )
    solve_h = np.maximum(solve_h, reply_h + 0.2)
    first = opened + pd.to_timedelta(reply_h, unit="h")
    solved = opened + pd.to_timedelta(solve_h, unit="h")
    surveyed = rng.random(m) < SURVEY_SHARE
    # the score falls as the first reply slows, against the desk's normal
    score = (
        4.55
        - 0.6 * np.log2(np.maximum(reply_h / base, 0.25))
        - 0.12 * np.log2(np.maximum(solve_h / (base * 8), 0.25))
        + rng.normal(0, 0.55, m)
    )
    score = np.clip(np.round(score), 1, 5)
    survey_at = solved + pd.to_timedelta(SURVEY_DAYS * 24 + rng.uniform(2, 40, m), unit="h")
    pri = rng.choice(["Low", "Normal", "High", "Urgent"], m, p=[0.3, 0.5, 0.15, 0.05])
    return pd.DataFrame(
        {
            "opened_at": opened.round("s"),
            "account": t["account"].to_numpy(),
            "plan": t["plan"].to_numpy(),
            "desk": desk,
            "priority": pri,
            "first_reply_at": first.round("s"),
            "solved_at": solved.round("s"),
            "surveyed": surveyed,
            "score": np.where(surveyed, score, np.nan),
            "survey_at": survey_at.round("s"),
        }
    )


def _ledger(
    accounts: list[Account],
    movements: pd.DataFrame,
    invoices: pd.DataFrame,
    teams: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Finance's ledger: subscription revenue earned each day by segment (MRR × 12 ÷ 365),
    services revenue and billings as invoiced (each invoice once: the ledger never saw S10's
    copies), hosting, payroll by team at each month end, marketing by channel each Monday."""
    seg = {a.code: a.segment for a in accounts}
    days = pd.date_range(co.START, co.END, freq="D")
    out = []
    mv = movements.assign(segment=movements["account"].map(seg))
    for s in co.SEGMENTS:
        x = mv[mv["segment"] == s]
        before = float(x.loc[x["day"] < co.START, "mrr"].sum())
        daily = x[x["day"] >= co.START].groupby("day")["mrr"].sum()
        daily.index = pd.to_datetime(daily.index)
        mrr = before + daily.reindex(days, fill_value=0.0).cumsum()
        rev = np.round(mrr.to_numpy() * 12 / 365, 2)
        for d, v in zip(days, rev, strict=True):
            out.append((d.date(), 4000, float(v), s, None, None, "Subscription revenue"))
        host = rev * 0.105 * (1 + rng.normal(0, 0.04, len(rev)))
        for d, v in zip(days, host, strict=True):
            out.append((d.date(), 5000, round(float(v), 2), s, None, None, "Hosting"))
    real = invoices[~invoices["duplicate"]]
    svc = real[real["kind"] == "Services"].groupby(["day", "segment"])["amount"].sum()
    for (d, s), v in svc.items():
        out.append((d, 4100, round(float(v), 2), s, None, None, "Services revenue"))
    bill = real.groupby("day")["amount"].sum()
    for d, v in bill.items():
        out.append((d, 1200, round(float(v), 2), None, None, None, "Billings posted from billing"))
    tw = teams.copy()
    tw["month"] = pd.to_datetime(tw["week"]).dt.to_period("M")
    month_hc = tw.groupby(["month", "team"])["headcount"].last()
    for (month, team), hc in month_hc.items():
        end = month.to_timestamp(how="end").date()
        if end > co.END:
            continue
        cost = hc * COST_PER_HEAD[team] / 12 * (1 + rng.normal(0, 0.01))
        out.append((end, 6000, round(float(cost), 2), None, team, None, "Payroll"))
    for w in pd.date_range(co.START, co.END, freq="W-MON"):
        day = w.date()
        years = (day - co.START).days / 365.25
        for ch, amt in MARKETING_A_WEEK.items():
            v = amt * (1 + GROWTH) ** years * (1 + rng.normal(0, 0.08))
            if ch == "Paid search" and _between(day, EVENTS["paid_search_broad"]):
                v *= 1.6  # S1: the broad-match campaign spends more for weaker leads
            out.append((day, 6100, round(float(v), 2), None, "Marketing", ch, "Marketing programs"))
    led = pd.DataFrame(
        out, columns=["day", "account_code", "amount", "segment", "team", "channel", "memo"]
    )
    return led.sort_values(["day", "account_code", "segment", "team", "channel"], kind="stable",
                           na_position="first").reset_index(drop=True)  # fmt: skip
