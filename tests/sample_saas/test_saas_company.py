# SPDX-License-Identifier: Apache-2.0
"""Lamp Software, the US software-and-services sample company (docs/plans/sample-saas.md):
deterministic, a prefix every night, American through and through, personal columns never in the
Business Model, people counted by team only, and the answer key planted where it says (the
oracles read the generator's frames, no run). The golden night's Sweep is
tests/e2e/test_saas_nights.py (needs `make dev`)."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tests.fixtures.sample_saas import company as co
from tests.fixtures.sample_saas.build import EVENTS
from tests.fixtures.sample_saas.generate import APP, DW, PERSONAL, SaasCompany, generate
from tests.fixtures.sample_saas.ontology import sample_ontology

D = dt.date
EXPECTED = json.loads((Path(__file__).parent / "expected.json").read_text())


@pytest.fixture(scope="module")
def c() -> SaasCompany:
    return generate(as_of=co.GOLDEN)


def _accounts(c: SaasCompany) -> pd.DataFrame:
    return c.app["accounts"].set_index("account_id")


def _weekly(s: pd.Series, day: pd.Series) -> pd.Series:
    return s.groupby(pd.to_datetime(day).dt.to_period("W").to_numpy()).mean()


def _span(s: pd.Series, a: str, b: str) -> pd.Series:
    idx = pd.PeriodIndex(s.index)
    return s[(idx.start_time >= pd.Timestamp(a)) & (idx.start_time < pd.Timestamp(b))]


# --- determinism and the prefix rule -----------------------------------------------------


def test_same_seed_same_bytes(c: SaasCompany) -> None:
    assert generate(as_of=co.GOLDEN).data_hash() == c.data_hash()


def test_hash_is_pinned(c: SaasCompany) -> None:
    """Changing the generator on purpose means bumping GENERATOR_VERSION and expected.json."""
    assert c.generator_version == EXPECTED["generator_version"]
    assert c.data_hash() == EXPECTED["data_hash"]


def test_other_seed_differs(c: SaasCompany) -> None:
    assert generate(seed=7, as_of=co.GOLDEN).data_hash() != c.data_hash()


# (source, table, key, columns a later day may fill in)
HISTORY = [
    ("app", "mrr_movements", "movement_id", ()),
    ("app", "invoices", "invoice_id", ("status", "paid_date")),
    ("app", "payments", "payment_id", ()),
    ("app", "leads", "lead_id", ("status", "opportunity_id", "first_touch_at",
                                 "first_touch_hours")),
    ("app", "opportunities", "opportunity_id", ("stage", "closed_date", "account_id")),
    ("support", "tickets", "ticket_id", ("first_reply_at", "solved_at", "solved_date",
                                         "satisfaction", "surveyed_date")),
    ("finance", "gl_entries", "entry_id", ()),
]  # fmt: skip


def _frame(c: SaasCompany, src: str, table: str) -> pd.DataFrame:
    return c.app[table] if src == "app" else c.dw[src][table]


@pytest.mark.parametrize(("src", "table", "key", "moving"), HISTORY)
def test_each_night_is_a_prefix_of_the_next(
    c: SaasCompany, src: str, table: str, key: str, moving: tuple[str, ...]
) -> None:
    """What a night saw never changes later, but for the columns a later day fills in."""
    early = _frame(generate(as_of=D(2026, 11, 20)), src, table).set_index(key)
    later = _frame(c, src, table).set_index(key).loc[early.index]
    keep = [x for x in early.columns if x not in moving]
    pd.testing.assert_frame_equal(early[keep], later[keep], check_dtype=False)


def test_the_stream_runs_to_the_end_of_march() -> None:
    last = generate(as_of=co.END + dt.timedelta(days=1))
    assert pd.to_datetime(last.app["invoices"]["invoice_date"]).max().date() >= D(2027, 3, 28)
    with pytest.raises(ValueError):
        generate(as_of=co.END + dt.timedelta(days=2))


# --- the company: size, money, American -----------------------------------------------------


def test_the_company_is_the_size_the_plan_says(c: SaasCompany) -> None:
    from tests.fixtures.sample_saas.brochure import mrr_by_account

    def arr(day: dt.date) -> float:
        return float(mrr_by_account(c, day).sum()) * 12

    assert 14e6 < arr(co.START) < 16.5e6  # about $15M in Jan 2024
    assert 23e6 < arr(co.GOLDEN) < 28e6  # about $24–26M at the golden night
    mrr = mrr_by_account(c, co.GOLDEN)
    seg = _accounts(c)["segment"]
    by = mrr.groupby(mrr.index.map(seg)).agg(["size", "sum"])
    assert 1300 < len(mrr) < 1500
    assert 950 < by.loc["SMB", "size"] < 1100 and 280 < by.loc["Mid-market", "size"] < 400
    assert 30 <= by.loc["Enterprise", "size"] <= 45
    share = by["sum"] / by["sum"].sum()
    assert 0.2 < share["SMB"] < 0.3 and 0.3 < share["Mid-market"] < 0.42
    assert 0.35 < share["Enterprise"] < 0.45
    reg = mrr.groupby(mrr.index.map(_accounts(c)["region"])).sum() / mrr.sum()
    assert reg.idxmax() == "North America" and reg["APAC"] < reg["EMEA"]


def test_services_are_about_15_percent_of_revenue(c: SaasCompany) -> None:
    gl = c.dw["finance"]["gl_entries"]
    last = gl[pd.to_datetime(gl["entry_date"]) >= pd.Timestamp("2025-12-01")]
    svc = last.loc[last["account_code"] == 4100, "amount"].sum()
    rev = last.loc[last["account_code"].isin([4000, 4100]), "amount"].sum()
    assert 0.12 < svc / rev < 0.18


def test_about_210_people_counted_by_team(c: SaasCompany) -> None:
    tc = c.dw["finance"]["team_counts"]
    last = tc[tc["week_start"] == tc["week_start"].max()]
    assert 200 <= last["headcount"].sum() <= 215
    assert sorted(last["team"]) == sorted(co.TEAMS)
    # counts only: no column could name a person
    assert set(tc.columns) == {"week_start", "team", "department", "headcount", "joiners",
                               "leavers", "open_roles"}  # fmt: skip


INDIAN = re.compile(r"lakh|crore|\bgst|gstin|rupee|₹|\binr\b|aadhaar|ifsc|\bpan\b|\bL\)", re.I)


def _texts(v: Any) -> list[str]:
    if isinstance(v, dict):
        return [t for k, x in v.items() if k != "unit" for t in _texts(x)]
    if isinstance(v, list | tuple):
        return [t for x in v for t in _texts(x)]
    return [v] if isinstance(v, str) else []


def test_no_indian_terms_anywhere(c: SaasCompany) -> None:
    texts: list[str] = []
    for df in [*c.app.values(), *(t for s in c.dw.values() for t in s.values())]:
        texts += [str(x) for x in df.columns]
        for col in df.columns:
            if df[col].dtype == object:
                texts += [str(x) for x in df[col].dropna().unique()[:2000]]
    for ch in sample_ontology():
        texts += _texts(ch.body)
    assert not [t for t in texts if INDIAN.search(t)]


def test_us_settings(c: SaasCompany) -> None:
    assert (co.CURRENCY, co.TIMEZONE, co.FISCAL_YEAR_START_MONTH) == ("USD", "America/New_York", 1)
    assert set(c.app["accounts"]["region"]) == set(co.REGIONS)
    emails = pd.concat([c.app["accounts"]["billing_email"], c.app["leads"]["contact_email"],
                        c.dw["support"]["tickets"]["contact_email"]])  # fmt: skip
    assert emails.str.endswith(".example").all()


# --- personal columns --------------------------------------------------------------------


def test_personal_columns_are_found_by_the_scan_rules(c: SaasCompany) -> None:
    from othor.connectors.classify import Col, TableFacts, classify, personal_kind

    for where, cols in PERSONAL.items():
        for col in cols:
            assert personal_kind(col, people_table=False), (where, col)
    # and no table is excluded whole for them: each keeps its business columns
    for name, df in [*c.app.items(), *((n, d) for s in c.dw.values() for n, d in s.items())]:
        facts = TableFacts("s", name, tuple(Col(str(x), "text") for x in df.columns), len(df))
        assert classify(facts, co.GOLDEN).use != "excluded", name


def test_the_business_model_never_names_a_personal_column() -> None:
    personal = {col.lower() for cols in PERSONAL.values() for col in cols}

    def cols(v: Any) -> set[str]:
        if isinstance(v, dict):
            out = {str(v["col"]).lower()} if "col" in v else set()
            for k in ("column", "status_column", "identity_column", "created_column"):
                if isinstance(v.get(k), str):
                    out.add(v[k].lower())
            return out | {x for y in v.values() for x in cols(y)}
        if isinstance(v, list):
            return {x for y in v for x in cols(y)}
        return set()

    used = {x for ch in sample_ontology() for x in cols(ch.body)}
    assert not used & personal


# --- the answer key, from the frames --------------------------------------------------------


def test_s1_paid_search_leads_stop_becoming_opportunities(c: SaasCompany) -> None:
    ld = c.app["leads"]
    paid = ld[ld["lead_source"] == "Paid search"]
    rate = _weekly(paid["opportunity_id"].notna().astype(float), paid["created_date"])
    before = _span(rate, "2026-05-01", "2026-09-14").mean()
    after = _span(rate, "2026-09-14", "2026-11-23").mean()
    assert before > 0.25 and after < 0.15
    others = ld[ld["lead_source"] != "Paid search"]
    o_rate = _weekly(others["opportunity_id"].notna().astype(float), others["created_date"])
    assert abs(_span(o_rate, "2026-09-14", "2026-11-23").mean() / _span(
        o_rate, "2026-05-01", "2026-09-14").mean() - 1) < 0.25  # fmt: skip


def test_s2_pipeline_cover_below_3x_for_q1() -> None:
    from tests.fixtures.sample_saas.ontology import NEW_BUSINESS_QUARTER, PIPELINE_DAYS

    o = generate(as_of=co.GOLDEN).app["opportunities"]
    nb = o[o["opportunity_type"] == "New business"]
    day = co.GOLDEN - dt.timedelta(days=1)
    open_ = nb[(nb["closed_date"].isna()) & (nb["created_date"] <= day)]
    soon = open_[open_["close_date"] <= day + dt.timedelta(days=PIPELINE_DAYS)]
    assert soon["amount"].sum() / float(NEW_BUSINESS_QUARTER) < 3


def test_s3_bookings_bunch_at_quarter_end(c: SaasCompany) -> None:
    o = c.app["opportunities"]
    won = o[(o["stage"] == "Closed won") & (o["opportunity_type"] == "New business")]
    day = pd.to_datetime(won["closed_date"])
    qend = day + pd.offsets.QuarterEnd(0)
    late = (qend - day).dt.days < 14
    # 14 of ~91 days would be 15% if deals closed evenly; about twice that close in them
    assert won.loc[late.to_numpy(), "amount"].sum() / won["amount"].sum() > 0.28


def test_s4_team_desk_replies_slow_then_satisfaction_slips(c: SaasCompany) -> None:
    t = c.dw["support"]["tickets"]
    team = t[(t["team"] == "Team desk") & t["first_reply_at"].notna()]
    hours = (team["first_reply_at"] - team["opened_at"]).dt.total_seconds() / 3600
    reply = _weekly(hours, team["opened_date"])
    assert _span(reply, "2026-10-05", "2026-11-30").mean() > 1.8 * _span(
        reply, "2026-04-01", "2026-09-01").mean()  # fmt: skip
    rated = t[(t["team"] == "Team desk") & t["satisfaction"].notna()]
    happy = _weekly((rated["satisfaction"] >= 4).astype(float), rated["surveyed_date"])
    assert _span(happy, "2026-10-19", "2026-11-30").mean() < _span(
        happy, "2026-04-01", "2026-09-01").mean() - 0.12  # fmt: skip
    # two weeks later: the survey week of the slower replies
    assert _span(happy, "2026-09-21", "2026-10-05").mean() > _span(
        happy, "2026-10-19", "2026-11-30").mean()  # fmt: skip


def test_s5_the_quiet_key_account(c: SaasCompany) -> None:
    u = c.dw["product"]["usage_weekly"]
    q = u[u["account_id"] == co.QUIET_ACCOUNT].set_index("week_start")
    use = q["seats_used"] / q["seats_bought"]
    before = use[(use.index >= D(2026, 8, 1)) & (use.index < D(2026, 10, 5))].mean()
    after = use[use.index >= D(2026, 10, 12)].mean()
    assert 0.4 < 1 - after / before < 0.5  # down about 45%
    o = c.app["opportunities"]
    renewal = o[(o["account_id"] == co.QUIET_ACCOUNT) & (o["opportunity_type"] == "Renewal")
                & o["closed_date"].isna()]  # fmt: skip
    assert list(renewal["close_date"]) == [co.QUIET_RENEWAL]
    assert (co.QUIET_RENEWAL - co.GOLDEN).days == 70
    billed = c.app["invoices"]
    billed = billed[(billed["account_id"] == co.QUIET_ACCOUNT)
                    & (billed["invoice_type"] == "Subscription")]  # fmt: skip
    assert billed["amount"].tail(3).nunique() == 1  # revenue hasn't moved yet


def test_s6_emea_starter_cancellations_more_than_double(c: SaasCompany) -> None:
    mv = c.app["mrr_movements"]
    acc = _accounts(c)
    churn = mv[mv["movement_type"] == "Churn"]
    who = acc.loc[churn["account_id"]]
    emea = churn[((who["region"] == "EMEA") & (who["plan"] == "Starter")).to_numpy()]
    day = pd.to_datetime(emea["movement_date"])
    before = ((day >= "2025-10-05") & (day < "2026-10-05")).sum() / 52
    after = ((day >= "2026-10-05") & (day < "2026-11-30")).sum() / 8
    assert after > 2 * before
    price = mv[mv["movement_type"] == "Price change"]
    assert set(acc.loc[price["account_id"], "region"]) == {"EMEA"}
    assert pd.to_datetime(price["movement_date"]).min() >= pd.Timestamp(EVENTS["emea_price_rise"])


def test_s7_apac_card_failures_jump_from_one_date(c: SaasCompany) -> None:
    p = c.app["payments"]
    p = p[p["method"] == "Card"]
    region = _accounts(c).loc[p["account_id"], "region"].to_numpy()
    failed = (p["status"] == "failed").astype(float)
    day = pd.to_datetime(p["attempted_on"])
    start = pd.Timestamp(EVENTS["apac_card_provider"][0])
    apac = region == "APAC"
    assert failed[apac & (day >= start)].mean() > 3 * failed[apac & (day < start)].mean()
    assert failed[~apac & (day >= start)].mean() < 0.08


def test_s8_enterprise_pays_12_days_later_than_last_year(c: SaasCompany) -> None:
    inv = c.app["invoices"]
    seg = _accounts(c).loc[inv["account_id"], "segment"].to_numpy()
    paid = inv[(seg == "Enterprise") & inv["paid_date"].notna()]
    days = (pd.to_datetime(paid["paid_date"]) - pd.to_datetime(paid["invoice_date"])).dt.days
    when = pd.to_datetime(paid["paid_date"])
    now = days[(when >= "2026-10-20") & (when < "2026-11-30")].mean()
    year_ago = days[(when >= "2025-10-20") & (when < "2025-11-30")].mean()
    assert 9 < now - year_ago < 15


def test_s9_team_desk_leavers_come_before_the_slower_replies(c: SaasCompany) -> None:
    tc = c.dw["finance"]["team_counts"]
    desk = tc[tc["team"] == "Team desk"].set_index("week_start")
    left = desk.loc[(desk.index >= D(2026, 8, 1)) & (desk.index < D(2026, 9, 7)), "leavers"]
    assert left.sum() == 5
    assert desk.loc[desk.index.max(), "open_roles"] >= 4
    others = tc[(tc["team"] != "Team desk") & (tc["week_start"] >= D(2026, 8, 1))]
    assert others.groupby("team")["leavers"].sum().max() <= 3


def test_s10_one_day_of_duplicated_invoices(c: SaasCompany) -> None:
    inv = c.app["invoices"]
    copies = inv[inv["invoice_no"].str.startswith("INV-R")]
    assert set(copies["invoice_date"]) == {EVENTS["duplicate_invoices"]}
    day = inv[(inv["invoice_date"] == EVENTS["duplicate_invoices"])
              & (inv["invoice_type"] == "Subscription")]  # fmt: skip
    assert len(day) == 2 * len(copies) and copies["paid_date"].isna().all()
    gl = c.dw["finance"]["gl_entries"]
    posted = gl[(gl["account_code"] == 1200) & (gl["entry_date"] == EVENTS["duplicate_invoices"])]
    billed = inv[(inv["invoice_date"] == EVENTS["duplicate_invoices"])]
    assert abs(billed["amount"].sum() - posted["amount"].sum() - copies["amount"].sum()) < 0.01
    voided = generate(as_of=EVENTS["duplicates_voided"] + dt.timedelta(days=1)).app["invoices"]
    assert (voided.loc[voided["invoice_no"].str.startswith("INV-R"), "status"] == "void").all()


def test_s11_mid_market_net_retention_about_118(c: SaasCompany) -> None:
    from tests.fixtures.sample_saas.brochure import net_retention

    assert 1.15 < net_retention(c, "Mid-market", co.GOLDEN) < 1.21
    assert net_retention(c, "SMB", co.GOLDEN) < 1.0


# --- the sign-up's facts ------------------------------------------------------------------


def test_brochure_facts_are_computed() -> None:
    catalog = pytest.importorskip("othor_site.samples.catalog")  # the website edition only
    from tests.fixtures.sample_saas.brochure import facts

    got = facts()
    assert re.fullmatch(r"1,[34]\d\d paying accounts", got["figures"][0])
    assert re.fullmatch(r"\$2\dM recurring revenue a year", got["figures"][1])
    assert got["figures"][2] == "3 sales regions"
    assert re.fullmatch(r"1[12]\d% net retention in mid-market", got["figures"][3])
    assert APP not in got["line"] and DW not in got["line"]
    b = catalog.BIKEAPP
    assert b.sales == got["sales"]
    assert [f"{f} {w}" for f, w in b.figures] == got["figures"]
    assert got["enterprise_share"] in dict(b.slides)["Who buys from Lamp Software"]


# --- install ---------------------------------------------------------------------------------


def test_install_saas_sets_up_the_company_once(tmp_path) -> None:
    import sqlalchemy as sa

    from othor.connectors.models import Source
    from othor.core.db import make_engine, make_session_factory
    from othor.core.models import Company, SetupState
    from othor.core.tenancy import tenant_scope
    from othor.engine.models import Watch
    from othor.migrations.runner import upgrade
    from othor.ontology import levels, service
    from othor.ontology.compiler.api import compile_version
    from tests.fixtures.sample_saas.install import install_saas
    from tests.fixtures.sample_saas.ontology import watches
    from tests.integration.run_world import engine_ctx

    url = f"sqlite:///{tmp_path / 'meta.db'}"
    upgrade(url)
    ctx = engine_ctx(make_session_factory(make_engine(url)), tmp_path)
    got = install_saas(ctx, as_of=co.GOLDEN)
    assert got.created and got.currency == "USD"
    with ctx.sf() as s, tenant_scope(got.company_id):
        company = s.scalars(sa.select(Company).where(Company.id == got.company_id)).one()
        assert (company.name, company.timezone, company.fiscal_year_start_month,
                company.paused) == (co.NAME, co.TIMEZONE, 1, True)  # fmt: skip
        assert sorted(s.scalars(sa.select(Source.name))) == sorted([APP, DW])
        assert s.scalars(sa.select(SetupState.current_step)).one() == "done"
        metrics = {r.key for r in service.active(s, ["metric"])}
        assert {"arr", "first_reply_hours", "lead_to_opportunity", "headcount"} <= metrics
        assert len(service.active(s, ["goal"])) == 3
        headline = [r.key for r in service.active(s, ["metric"]) if r.body.get("headline")]
        assert sorted(headline) == ["arr", "bookings", "collections", "first_reply_hours",
                                    "revenue"]  # fmt: skip
        assert sorted(w.label for w in s.scalars(sa.select(Watch))) == sorted(
            w["label"] for w in watches()
        )
        lv = levels.check(s)
        assert lv.level == 3, [(i.key, i.done) for i in lv.items if not i.done]
        spec = compile_version(s, company)  # the Business Model compiles
        assert spec is not None
    assert not install_saas(ctx, as_of=co.GOLDEN).created
