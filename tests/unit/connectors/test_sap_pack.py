# SPDX-License-Identifier: Apache-2.0
"""The SAP pack (Step A, 12 Dec 2026): Business One recognised from its tables, SAP's personal
tables and columns never read, and the drafted Business Model computing the planted values.

The personal-column rules here only add to the shared ones: every name the shared rules call
personal stays personal with the same kind, and a table that isn't SAP's is sorted exactly as
before (tests/unit/connectors/test_classify.py runs unchanged beside this file)."""

from __future__ import annotations

import itertools
import re
from decimal import Decimal

import pytest

from othor.connectors import sap
from othor.connectors.classify import (
    Col,
    TableFacts,
    _shared_kind,
    classify,
    looks_like,
    personal_columns,
    personal_kind,
)
from othor.connectors.sql.query_log import QueryLog, identifiers
from othor.ontology.types import validate_body
from othor.setup.compute import Runner, compile_drafts
from othor.setup.rules_draft import rule_drafts
from othor.setup.suggest_sources import suggest
from tests.fixtures import sap_b1
from tests.fixtures.sample_company import extras
from tests.guards.test_plain_words import TERMS
from tests.unit.connectors.conftest import TODAY as SAMPLE_TODAY

COMPANY = {
    "fiscal_year_start_month": 4,
    "timezone": "Asia/Kolkata",
    "currency": "INR",
    "number_format": "indian",
    "week_starts": "monday",
}
B1 = {t.name: t for t in sap_b1.facts()}


# --- recognising SAP ------------------------------------------------------------------------


def test_business_one_is_recognised_from_its_tables():
    assert sap.product(B1) == "b1"
    assert sap.label(B1) == "SAP Business One"


def test_s4_is_recognised_from_its_tables():
    assert sap.product(["ACDOCA", "BKPF", "BSEG", "KNA1", "T001"]) == "s4"
    assert sap.label(["acdoca", "vbrk"]) == "SAP S/4HANA or ECC"


@pytest.mark.parametrize(
    "names",
    [
        ["invoices", "credit_notes", "customers"],
        ["OINV"],  # one table called oinv is not SAP
        ["oinv", "orders", "items"],
        [],
    ],
)
def test_other_databases_are_not_sap(names):
    assert sap.product(names) is None


def test_a_known_name_without_sap_keys_is_not_an_sap_table():
    assert sap.plain_table("OINV", ["DocEntry", "DocTotal"]) == "Sales invoices"
    assert sap.plain_table("oinv", ["id", "amount"]) is None
    assert sap.plain_table("VBRK", ["MANDT", "VBELN"]) == "Billing documents"
    assert sap.plain_table("vbrk", ["id"]) is None


def test_sap_tables_get_plain_labels():
    lab = {n: looks_like(t, classify(t, sap_b1.TODAY)) for n, t in B1.items()}
    assert lab["OINV"] == "Sales invoices · amount, customer, tax, date"
    assert lab["JDT1"] == "Journal lines · debit, credit, date"
    assert lab["OINM"] == "Stock movements · value, item, warehouse, date"
    # no personal column, and no SAP code, in a label
    assert not any(re.search(r"CardName|Address|LicTradNum|OINV|JDT1", v) for v in lab.values())


# --- personal data (non-negotiable 3) -------------------------------------------------------


@pytest.mark.parametrize(("table", "want"), sorted(sap_b1.PERSONAL.items()))
def test_sap_personal_columns_are_found(table, want):
    got = {c for c, _k in personal_columns(B1[table])}
    assert got == want, (got - want, want - got)


@pytest.mark.parametrize("table", ["OCRD", "OCPR", "OHEM"])
def test_tables_about_people_are_excluded(table):
    assert classify(B1[table], sap_b1.TODAY).use == "excluded"


@pytest.mark.parametrize("table", ["OINV", "ORIN", "ORDR", "ORCT", "JDT1", "OINM"])
def test_sap_documents_are_used_without_their_personal_columns(table):
    """OINV carries the customer's name, address and tax number (three personal kinds, which
    exclude a table elsewhere): it is the invoice table, used without those columns."""
    got = classify(B1[table], sap_b1.TODAY)
    assert got.use == "metric_source"
    assert {c for c, _k in got.personal} == sap_b1.PERSONAL.get(table, set())


@pytest.mark.parametrize(
    ("table", "cols"),
    [
        ("OHEM", ["empID", "salary", "dept"]),
        ("HEM6", ["empID", "roleID"]),
        ("OUSR", ["USERID", "U_NAME"]),
        ("ADRC", ["ADDRNUMBER", "CITY1", "POST_CODE1"]),
        ("ADR6", ["ADDRNUMBER", "SMTP_ADDR"]),
        ("PA0008", ["PERNR", "BETRG"]),
        ("HRP1001", ["OBJID"]),
        ("PCL2", ["RELID"]),
        ("BUT000", ["PARTNER", "NAME_FIRST"]),
    ],
)
def test_whole_personal_tables_have_every_column_personal(table, cols):
    t = TableFacts("dbo", table, tuple(Col(c, "text") for c in cols), 10)
    assert {c for c, _k in personal_columns(t)} == set(cols)
    assert classify(t, sap_b1.TODAY).use == "excluded"


def test_s4_customer_master_columns_are_personal():
    cols = ["MANDT", "KUNNR", "NAME1", "NAME2", "STRAS", "ORT01", "PSTLZ", "TELF1", "TELFX"]
    cols += ["STCD1", "STCD3", "LAND1", "REGIO", "KTOKD"]
    t = TableFacts("SAPSR3", "KNA1", tuple(Col(c, "text") for c in cols), 50)
    got = {c for c, _k in personal_columns(t)}
    assert got == {"NAME1", "NAME2", "STRAS", "ORT01", "PSTLZ", "TELF1", "TELFX", "STCD1", "STCD3"}
    assert classify(t, sap_b1.TODAY).use == "excluded"
    bank = TableFacts("SAPSR3", "LFBK", (Col("LIFNR", "text"), Col("BANKN", "text")), 5)
    assert {c for c, _k in personal_columns(bank)} == {"BANKN"}


def test_plain_words_outside_sap_tables_stay_readable():
    """City, Block, Fax are personal in an SAP table only; elsewhere they mean what they say."""
    t = TableFacts(
        "public",
        "plant_output",
        (Col("block", "text"), Col("city", "text"), Col("output", "decimal")),
        10,
    )
    assert personal_columns(t) == ()


# The shared rules can't be loosened: every name they find is still found, with its kind.
_SHARED_NAMES = sorted(
    {c for _s, _src, _t, c in extras.PERSONAL}
    | {
        "email",
        "contact_email",
        "phone",
        "mobile_no",
        "pan",
        "pan_no",
        "aadhaar",
        "bank_account",
        "ifsc",
        "address",
        "dob",
        "date_of_birth",
        "salary",
        "full_name",
        "name",
        "employee_name",
        "e_mail",
        "street",
        "address_line_1",
    }
)


@pytest.mark.parametrize(("name", "people"), list(itertools.product(_SHARED_NAMES, (False, True))))
def test_sap_rules_never_loosen_the_shared_rules(name, people):
    shared = _shared_kind(name, people_table=people)
    if shared is not None:
        assert personal_kind(name, people_table=people) == shared


def test_non_sap_tables_sort_exactly_as_before(all_tables):
    """Every table of the sample company (and its filler tables) gets the same personal columns
    and the same use with the SAP pack as the shared rules alone give."""
    for t in all_tables.values():
        got = classify(t, SAMPLE_TODAY)
        shared = tuple(
            (c.name, k)
            for c in t.columns
            if (k := _shared_kind(c.name, people_table=_people(t))) is not None
        )
        assert got.personal == shared, t.name
        assert not sap.is_business_table(t.name, [c.name for c in t.columns])


def _people(t: TableFacts) -> bool:
    from othor.connectors.classify import _BARE_CONTACT, is_people_table

    return is_people_table(t.name) or any(_BARE_CONTACT.match(c.name.lower()) for c in t.columns)


def test_three_personal_kinds_still_exclude_a_non_sap_table():
    cols = (
        Col("DocEntry", "int"),
        Col("CardName", "text"),
        Col("Address", "text"),
        Col("LicTradNum", "text"),
        Col("DocTotal", "decimal"),
        Col("DocDate", "timestamp"),
    )
    # the same columns under a name SAP doesn't use: excluded whole, as before
    assert classify(TableFacts("dbo", "imported_bills", cols, 10), sap_b1.TODAY).use == "excluded"
    # under OINV beside its key: the invoice table, without those three columns
    got = classify(TableFacts("dbo", "OINV", cols, 10), sap_b1.TODAY)
    assert got.use == "metric_source"


# --- the drafted Business Model -------------------------------------------------------------


@pytest.fixture(scope="module")
def drafts():
    cat = sap_b1.catalog()
    return cat, rule_drafts(cat, [], rules=[], vocabulary=[])


def test_the_pack_drafts_its_metrics_first_and_only_them(drafts):
    _cat, got = drafts
    keys = [d.key for d in got]
    assert keys == list(sap_b1.KEYS), keys  # no "OINV · count" beside them
    for d in got:
        assert d.state == "needs_confirmation"  # a draft until the owner applies it (rule 6)
        assert d.origin["rule"].startswith("SAP Business One pack")
        validate_body("metric", d.body)


def test_the_drafts_never_name_a_personal_column(drafts):
    _cat, got = drafts
    # CardCode is personal only inside OCPR (a whole table about people); elsewhere it's a key
    personal = {c.lower() for cols in sap_b1.PERSONAL.values() for c in cols} - {"cardcode"}
    for d in got:
        assert not _columns(d.body) & personal, d.key


def _columns(x) -> set[str]:
    """Every column a body names: {"col": …} anywhere, and its date column."""
    if isinstance(x, dict):
        out = {str(x["col"]).lower()} if "col" in x else set()
        if isinstance(x.get("date"), str):
            out.add(x["date"].lower())
        return out | {c for v in x.values() for c in _columns(v)}
    if isinstance(x, list):
        return {c for v in x for c in _columns(v)}
    return set()


def test_the_drafts_words_are_plain(drafts):
    _cat, got = drafts
    for d in got:
        for k in ("name", "description"):
            assert not TERMS.search(d.body.get(k, "")), (d.key, d.body.get(k))
    for words in [*sap.B1_TABLES.values(), *sap.S4_TABLES.values(), *sap.PRODUCT_LABEL.values()]:
        assert not TERMS.search(words), words


def test_no_drafts_for_a_database_that_isnt_sap():
    cat = sap_b1.catalog()
    # the same tables without B1's partners and journal: not recognised, nothing drafted
    cat.tables = {k: t for k, t in cat.tables.items() if k[2] not in ("OCRD", "OJDT")}
    assert sap.b1_drafts(cat) == []


def test_drafts_compile_for_sql_server_and_read_no_personal_column(drafts):
    cat, got = drafts
    spec, errors = compile_drafts({}, {("metric", d.key): d.body for d in got}, cat, COMPANY)
    assert errors == {}
    sql = "\n".join(q for m in spec["metrics"].values() for q in (m.get("queries") or {}).values())
    assert "[CANCELED] = 'N'" in sql and "[TransType] IN ('13', '14', '24')" in sql
    ids = identifiers(sql)
    personal = {c.lower() for cols in sap_b1.PERSONAL.values() for c in cols}
    assert not ids & (personal - {"cardcode"}), ids & personal  # CardCode is a key, not personal


def test_drafted_values_equal_the_planted_ones(tmp_path):
    """The drafts compiled and run by code on the planted rows (DuckDB stands in for the source
    here; tests/integration/test_sap_b1.py runs the same on SQL Server)."""
    duck = tmp_path / "sap.duckdb"
    sap_b1.load_duckdb(str(duck))
    cat = sap_b1.catalog(source="SBODEMOIN", kind="gsheets", duck=True)
    got = sap.b1_drafts(cat)
    spec, errors = compile_drafts(
        {}, {("metric", x["key"]): validate_body("metric", x["body"]) for x in got}, cat, COMPANY
    )
    assert errors == {}
    run = Runner(spec, cat, lambda _s: None, QueryLog(), duck_path=duck)
    try:
        for key in sap_b1.KEYS:
            v = run.value(key, sap_b1.TODAY)
            assert v.state == "ok", (key, v)
            assert abs(v.value - sap_b1.EXPECTED[key]) < Decimal("0.0001"), (key, v.value)
    finally:
        run.close()


def test_drafts_are_the_same_every_time():
    a = rule_drafts(sap_b1.catalog(), [], rules=[], vocabulary=[])
    b = rule_drafts(sap_b1.catalog(), [], rules=[], vocabulary=[])
    assert [(d.key, d.body) for d in a] == [(d.key, d.body) for d in b]


# --- Othor AI suggests the SAP source --------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "Our accounts are in SAP Business One.",
        "We run sap b1 for invoicing",
        "Sales and stock are in SAP.",
    ],
)
def test_naming_sap_suggests_sql_server(message):
    got = suggest([], message, [], set())
    sap_sug = [x for x in got if x.product]
    assert len(sap_sug) == 1
    x = sap_sug[0]
    assert (x.kind, x.name) == ("sqlserver", "SAP Business One")
    assert x.title == "SQL Server · SAP Business One"
    assert "SQL Server" in x.text and not TERMS.search(x.text)


@pytest.mark.parametrize(
    "message", ["We moved to S/4HANA last year.", "Our SAP runs on HANA", "Books are in Tally."]
)
def test_s4_or_hana_or_other_systems_suggest_nothing_yet(message):
    assert not [x for x in suggest([], message, [], set()) if x.product]


def test_the_suggestion_goes_once_a_sql_server_source_is_connected():
    from othor.setup.suggest_sources import without_connected_kinds

    got = suggest(["SAP Business One"], "", [], set())
    assert [x.name for x in got] == ["SAP Business One"]
    assert without_connected_kinds(got, {"sqlserver"}) == []


# --- the pack's personal columns stay out of queries, samples and prompts ---------------------


class _Res:
    def __init__(self, rows):
        self._rows, self.returns_rows = rows, True

    def fetchall(self):
        return self._rows


class _Conn:
    """Answers the scan's two aggregate queries per table and keeps every statement."""

    def __init__(self, n_rows: int):
        self.n, self.sql = n_rows, []

    def execute(self, stmt, params=None):
        text = str(stmt)
        self.sql.append(text)
        if "TOP" in text and "1 AS x" in text:
            return _Res([(self.n,)])
        n_cols = text.count("count(DISTINCT") + text.count(", NULL, NULL, NULL") // 3
        return _Res([(self.n, *([self.n, 1, None, None] * max(n_cols, 0)))])

    def rollback(self):
        pass


@pytest.mark.parametrize("sample", [False, True])
@pytest.mark.parametrize("table", sorted(sap_b1.TABLES))
def test_the_scan_never_reads_an_sap_personal_column(table, sample):
    """The scan's count and statistics (and the sampled statistics of a big table) name no
    personal column, and the query guard would refuse one that did."""
    from othor.connectors.sql.engine import SqlCreds
    from othor.connectors.sql.scan import Catalog, scan_table

    raw = [(c, t.split("(")[0].lower()) for c, t, _k in sap_b1.TABLES[table]]
    est = 5_000_000 if sample else len(sap_b1.ROWS.get(table, []))
    cat = Catalog({"dbo": [(table, raw)]}, {("dbo", table): est}, {})
    log = QueryLog()
    conn = _Conn(len(sap_b1.ROWS.get(table, [])) or 1)
    got = scan_table(conn, SqlCreds("mssql", "h", 1433, "d", "u", "p"), cat, "dbo", table, raw, log,
                     sap_b1.TODAY)  # fmt: skip
    personal = {c.lower() for c in sap_b1.PERSONAL.get(table, set())}
    assert {c.name.lower() for c in got.columns if c.personal_kind} == personal
    assert log.personal.get(("dbo", table.lower()), set()) == personal
    for sql in conn.sql:
        assert not identifiers(sql) & personal, sql
        assert sap_b1.SECRET not in sql


def test_the_models_inputs_hold_no_sap_personal_column():
    """What a model sees when drafting (names and kinds only) leaves every personal column out,
    and an excluded table shows none of its columns' names as usable."""
    from othor.setup import drafts as setup_drafts

    inputs = setup_drafts.catalog_input(sap_b1.catalog())
    seen = {(t["table"], c["column"]) for t in inputs for c in t["columns"]}
    for table, cols in sap_b1.PERSONAL.items():
        assert not {(table, c) for c in cols} & seen, table
    assert {t["table"] for t in inputs} >= {"OINV", "ORIN", "JDT1", "OINM"}
    assert not {"OCPR", "OHEM", "OCRD"} & {t["table"] for t in inputs}  # excluded whole


def test_the_query_guard_refuses_an_sap_personal_column():
    from othor.connectors.sql.query_log import PersonalColumnInQuery, guard_sql

    personal = {"oinv": {"cardname", "address", "lictradnum"}}
    with pytest.raises(PersonalColumnInQuery):
        guard_sql(
            "SELECT [CardName], sum([DocTotal]) FROM [dbo].[OINV] GROUP BY [CardName]", personal
        )
