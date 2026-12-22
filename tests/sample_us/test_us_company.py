# SPDX-License-Identifier: Apache-2.0
"""Sunny Oak Snacks, the US sample company (docs/plans/sample-us.md, docs/11): deterministic,
a prefix every night, US through and through, personal columns never in the Business Model, and
the answer key planted where it says (the oracles read the generator's frames, no run)."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.fixtures.sample_us import company as co
from tests.fixtures.sample_us.build import EVENTS
from tests.fixtures.sample_us.generate import ERP, PERSONAL, UsCompany, generate
from tests.fixtures.sample_us.ontology import sample_ontology

D = dt.date
EXPECTED = json.loads((Path(__file__).parent / "expected.json").read_text())


@pytest.fixture(scope="module")
def c() -> UsCompany:
    return generate(as_of=co.GOLDEN)


def _posted(c: UsCompany) -> pd.DataFrame:
    inv = c.erp["invoices"]
    inv = inv[inv["status"] == "POSTED"].copy()
    cust = c.erp["customers"].set_index("customer_id")
    inv["region"] = inv["customer_id"].map(cust["region"])
    inv["channel"] = inv["customer_id"].map(cust["channel"])
    inv["month"] = pd.to_datetime(inv["invoice_date"]).dt.to_period("M")
    return inv


# --- determinism and the prefix rule -----------------------------------------------------


def test_same_seed_same_bytes(c: UsCompany) -> None:
    assert generate(as_of=co.GOLDEN).data_hash() == c.data_hash()


def test_hash_is_pinned(c: UsCompany) -> None:
    """Changing the generator on purpose means bumping GENERATOR_VERSION and expected.json."""
    assert c.generator_version == EXPECTED["generator_version"]
    assert c.data_hash() == EXPECTED["data_hash"]


def test_other_seed_differs(c: UsCompany) -> None:
    assert generate(seed=7, as_of=co.GOLDEN).data_hash() != c.data_hash()


@pytest.mark.parametrize(
    ("table", "key"),
    [
        ("invoices", "invoice_id"),
        ("invoice_lines", "line_id"),
        ("credit_memos", "memo_id"),
        ("gl_entries", "entry_id"),
        ("bank_ledger", "entry_id"),
        ("sales_orders", "so_id"),
    ],
)
def test_each_night_is_a_prefix_of_the_next(c: UsCompany, table: str, key: str) -> None:
    """What a night saw never changes later: an earlier night's rows are the same rows."""
    early = generate(as_of=D(2026, 11, 20)).erp[table].set_index(key)
    later = c.erp[table].set_index(key).loc[early.index]
    pd.testing.assert_frame_equal(early, later, check_dtype=False)


def test_the_stream_runs_to_the_end_of_march() -> None:
    last = generate(as_of=co.END + dt.timedelta(days=1))
    assert pd.to_datetime(last.erp["invoices"]["invoice_date"]).max().date() >= D(2027, 3, 30)
    with pytest.raises(ValueError):
        generate(as_of=co.END + dt.timedelta(days=2))


# --- genuinely American --------------------------------------------------------------------

INDIAN = re.compile(r"lakh|crore|\bgst|gstin|rupee|₹|\binr\b|aadhaar|ifsc|\bpan\b|\bL\)", re.I)


def _texts(v: Any, key: str = "") -> list[str]:
    if isinstance(v, dict):
        return [t for k, x in v.items() if k not in ("unit",) for t in _texts(x, k)]
    if isinstance(v, list | tuple):
        return [t for x in v for t in _texts(x, key)]
    return [v] if isinstance(v, str) else []


def test_no_indian_terms_anywhere(c: UsCompany) -> None:
    texts: list[str] = []
    for df in [*c.erp.values(), *(t for s in c.dw.values() for t in s.values())]:
        texts += [str(x) for x in df.columns]
        for col in df.columns:
            if df[col].dtype == object:
                texts += [str(x) for x in df[col].dropna().unique()[:2000]]
    texts += _texts(c.sheets)
    for ch in sample_ontology():
        texts += _texts(ch.body)
    assert not [t for t in texts if INDIAN.search(t)]


def test_us_settings_and_formats(c: UsCompany) -> None:
    assert (co.CURRENCY, co.TIMEZONE, co.FISCAL_YEAR_START_MONTH) == ("USD", "America/Chicago", 1)
    assert set(c.erp["customers"]["ship_state"]) <= set(co.SALES_TAX)
    assert set(c.erp["customers"]["region"]) == set(co.REGIONS)
    assert c.erp["customers"]["ein"].str.fullmatch(r"\d{2}-\d{7}").all()
    (flash,) = c.sheets.values()
    assert flash["properties"]["locale"] == "en_US"
    weeks = [r[0] for r in flash["sheets"][0]["values"][1:]]
    assert all(re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", w) for w in weeks)


def test_sales_tax_only_on_taxable_accounts(c: UsCompany) -> None:
    inv = _posted(c)
    taxed = inv[inv["sales_tax"] > 0]
    assert set(taxed["channel"]) == {"Web store", "Corporate dining"}
    resale = c.erp["customers"].set_index("customer_id")["resale_cert_no"]
    assert resale[taxed["customer_id"].unique()].isna().all()


# --- personal columns --------------------------------------------------------------------


def test_personal_columns_are_found_by_the_scan_rules(c: UsCompany) -> None:
    from othor.connectors.classify import personal_kind

    for where, cols in PERSONAL.items():
        if where.startswith("Weekly Flash"):
            continue
        people = where.endswith("employee")
        for col in cols:
            assert personal_kind(col, people_table=people), (where, col)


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

    used = {x for ch in sample_ontology(with_flash=True) for x in cols(ch.body)}
    assert not used & personal


# --- the answer key, from the frames --------------------------------------------------------


def test_u1_southeast_falls_west_rises_net_about_flat(c: UsCompany) -> None:
    p = _posted(c).pivot_table(index="month", columns="region", values="net_amount", aggfunc="sum")
    nov, oct_ = p.loc[pd.Period("2026-11")], p.loc[pd.Period("2026-10")]
    change = nov - oct_
    assert change["Southeast"] < -600_000 and change["West"] > 600_000
    assert abs(change.sum()) * 3 < change.abs().sum() - abs(change.sum())


def test_u7_four_accounts_carry_over_half_and_rising(c: UsCompany) -> None:
    inv = _posted(c)
    m = inv.pivot_table(index="month", columns="customer_id", values="net_amount", aggfunc="sum")
    top = m.loc[pd.Period("2026-11")].nlargest(4).index
    share = m[top].sum(axis=1) / m.sum(axis=1)
    assert share[pd.Period("2026-11")] > 0.5
    assert share[pd.Period("2026-11")] - share[pd.Period("2025-12")] > 0.15


def test_u8a_route9_silent_with_a_twin_on_the_same_ein(c: UsCompany) -> None:
    inv, cust = _posted(c), c.erp["customers"].set_index("customer_id")
    last = pd.to_datetime(inv.loc[inv["customer_id"] == "C1030", "invoice_date"]).max().date()
    assert last < EVENTS["route9_silent"] + dt.timedelta(days=5)
    assert cust.loc["C1035", "ein"] == cust.loc["C1030", "ein"]
    assert cust.loc["C1030", "status"] == "active"


def test_u8b_seven_active_accounts_silent_90_days(c: UsCompany) -> None:
    inv, cust = _posted(c), c.erp["customers"]
    last = pd.to_datetime(inv.groupby("customer_id")["invoice_date"].max())
    active = cust[cust["status"] == "active"].set_index("customer_id")
    silent = [
        k
        for k in active.index
        if k in last and last[k] < pd.Timestamp(co.GOLDEN - dt.timedelta(days=90))
    ]
    assert sorted(silent) == sorted(co.SILENT_SINCE)


def test_u9_orders_pile_up_under_the_credit_review_limit(c: UsCompany) -> None:
    so = c.erp["sales_orders"]
    after = so[pd.to_datetime(so["order_date"]) >= pd.Timestamp(EVENTS["credit_review_from"])]
    below = ((after["amount"] >= 22_500) & (after["amount"] < 25_000)).sum()
    above = ((after["amount"] >= 25_000) & (after["amount"] < 27_500)).sum()
    assert below > 4 * above


def test_u10a_shipped_and_never_invoiced(c: UsCompany) -> None:
    fo = c.dw["dw"]["fact_order"]
    refs = set(c.erp["invoices"]["order_ref"])
    lost = fo[(fo["status"] == "Shipped") & ~fo["order_no"].isin(refs)]
    assert len(lost) >= 3 and 150_000 < lost["amount"].sum() < 400_000


def test_u2_on_time_at_cedar_rapids_steps_down(c: UsCompany) -> None:
    s = c.dw["dw"]["fact_shipment"]
    s = s[s["plant"] == "Cedar Rapids"]
    ok = pd.to_datetime(s["ship_date"]) <= pd.to_datetime(s["promised_date"])
    day = pd.to_datetime(s["ship_date"])
    before = ok[(day >= "2026-06-01") & (day < "2026-09-07")].mean()
    after = ok[(day >= "2026-09-21") & (day < "2026-11-30")].mean()
    assert before > 0.95 and after < 0.87


def test_u3_fresno_transit_spread_widens_level_holds(c: UsCompany) -> None:
    s = c.dw["dw"]["fact_shipment"].dropna(subset=["delivered_at"])
    s = s[s["plant"] == "Fresno"]
    days = (s["delivered_at"] - pd.to_datetime(s["shipped_at"])).dt.total_seconds() / 86400
    daily = days.groupby(s["delivered_date"]).mean()
    idx = pd.to_datetime(pd.Series(daily.index))
    prior = daily[((idx >= "2026-08-03") & (idx < "2026-11-02")).to_numpy()]
    recent = daily[(idx >= "2026-11-05").to_numpy()]
    assert recent.std() > 1.6 * prior.std()
    assert abs(recent.mean() / prior.mean() - 1) < 0.1


def test_u5_freight_per_case_jumps_from_october(c: UsCompany) -> None:
    gl, sl = c.erp["gl_entries"], c.dw["dw"]["fact_shipment_line"]
    cases = np.where(sl["uom"] == "EA", sl["qty"] / co.CASE_UNITS, sl["qty"])
    cases = (
        pd.Series(cases).groupby(pd.to_datetime(sl["ship_date"]).dt.to_period("M").to_numpy()).sum()
    )
    fr = gl[gl["account_code"] == 6210]
    freight = fr.groupby(pd.to_datetime(fr["entry_date"]).dt.to_period("M"))["amount"].sum()
    ratio = freight / cases
    assert ratio[pd.Period("2026-11")] > 1.25 * ratio[pd.Period("2026-08")]


def test_traps_eaches_and_void_invoices(c: UsCompany) -> None:
    sl = c.dw["dw"]["fact_shipment_line"]
    assert set(sl.loc[sl["uom"] == "EA", "item_code"].str[:5]) == {"FR-NB"}
    inv = c.erp["invoices"]
    voids = inv[inv["status"] == "VOID"]
    assert (
        len(voids) > 20
        and voids["order_ref"].isin(inv.loc[inv["status"] == "POSTED", "order_ref"]).all()
    )


# --- the Weekly Flash and the Sheets reader ---------------------------------------------


def test_u10b_the_flash_typo() -> None:
    c = generate(as_of=co.GOLDEN)
    (flash,) = c.sheets.values()
    rows = {(r[0], r[1]): r[2] for r in flash["sheets"][0]["values"][1:]}
    typed = float(rows[("11/21/2026", "Southwest")].replace(",", ""))
    inv = _posted(c)
    week = inv[
        (pd.to_datetime(inv["invoice_date"]) >= "2026-11-15")
        & (pd.to_datetime(inv["invoice_date"]) <= "2026-11-21")
    ]
    true = week.loc[week["region"] == "Southwest", "net_amount"].sum() / 1000
    assert abs(typed - true) > 100 and sorted(f"{typed:.1f}"[:2]) == sorted(f"{true:.1f}"[:2])


def test_the_sheets_reader_reads_the_flash_week_as_dates(c: UsCompany) -> None:
    """#385 (14 Dec 2026): US dates and "($K)" are read. The Flash stays out of the Business
    Model until the owner turns U10b on (ontology.FLASH_READABLE)."""
    from othor.connectors.sheets.detect import detect

    (flash,) = c.sheets.values()
    shape = detect(flash["sheets"][0], today=co.GOLDEN)
    week = next(col for col in shape.data_columns if col.header == "Week ending")
    assert week.kind == "date" and week.date_formats == ("mm/dd/yyyy",)
    sales = next(col for col in shape.data_columns if col.header == "Sales ($K)")
    assert sales.unit == "thousand"


# --- the sign-up's facts ------------------------------------------------------------------


def test_brochure_facts_are_computed() -> None:
    from tests.fixtures.sample_us.brochure import facts

    got = facts()
    assert got["figures"][0] == "2 plants" and got["figures"][3] == "5 sales regions"
    assert re.fullmatch(r"\d{1,2}% sold through warehouse clubs", got["figures"][2])
    assert "Iowa" in got["line"] and "California" in got["line"]
    assert ERP not in got["line"]
    catalog = pytest.importorskip("othor_site.samples.catalog")  # the website edition only

    assert catalog.SUNNY_OAK.sales == got["sales"] == "$81M"  # the wait's sales a year


# --- install ---------------------------------------------------------------------------------


def test_install_us_sets_up_the_company_once(tmp_path) -> None:
    import sqlalchemy as sa

    from othor.connectors.models import Source
    from othor.core.db import make_engine, make_session_factory
    from othor.core.models import Company, SetupState
    from othor.core.tenancy import tenant_scope
    from othor.migrations.runner import upgrade
    from othor.ontology import service
    from tests.fixtures.sample_us.install import install_us
    from tests.integration.run_world import engine_ctx

    url = f"sqlite:///{tmp_path / 'meta.db'}"
    upgrade(url)
    ctx = engine_ctx(make_session_factory(make_engine(url)), tmp_path)
    got = install_us(ctx, as_of=co.GOLDEN)
    assert got.created and got.currency == "USD"
    with ctx.sf() as s, tenant_scope(got.company_id):
        c = s.scalars(sa.select(Company).where(Company.id == got.company_id)).one()
        assert (c.name, c.timezone, c.fiscal_year_start_month, c.paused) == (
            co.NAME, co.TIMEZONE, 1, True,
        )  # fmt: skip
        names = sorted(s.scalars(sa.select(Source.name)))
        assert names == sorted([ERP, "sunnyoak_dw", "Weekly Flash"])
        assert s.scalars(sa.select(SetupState.current_step)).one() == "done"
        metrics = {r.key for r in service.active(s, ["metric"])}
        assert {"net_revenue", "on_time_shipping", "transit_days", "cases_shipped"} <= metrics
        # Business Model level 3 (owner, 14 Dec 2026): five goals, seven headline numbers and
        # the two watches, owned by the people who answer for them
        from othor.engine.models import Watch
        from othor.ontology import levels

        lv = levels.check(s)
        assert lv.level == 3, [(i.key, i.done) for i in lv.items if not i.done]
        assert len(service.active(s, ["goal"])) == 5
        headline = [r.key for r in service.active(s, ["metric"]) if r.body.get("headline")]
        assert len(headline) == 7
        assert sorted((w.label, w.owner_name) for w in s.scalars(sa.select(Watch))) == [
            ("Days sales outstanding", co.PEOPLE["finance"]["name"]),
            ("On-time shipping at Cedar Rapids", co.PEOPLE["operations"]["name"]),
        ]
    assert not install_us(ctx, as_of=co.GOLDEN).created
