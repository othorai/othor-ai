# SPDX-License-Identifier: Apache-2.0
"""Default use and personal columns, from names, types and statistics only (docs/05, docs/11)."""

from __future__ import annotations

import pytest

from othor.connectors.classify import Col, TableFacts, classify, personal_kind
from tests.fixtures.sample_company import extras
from tests.unit.connectors.conftest import TODAY

EXPECTED = {
    # docs/11 source table and the scan boards 2k–2kd
    "public.employee": ("excluded", None),
    "sales_dw.crm_contacts": ("excluded", None),
    "sales_dw.invoice_contacts": ("excluded", None),
    "public.stg_orders": ("ignored", "staging"),
    "public.etl_log": ("ignored", "log"),
    "public.invoice_print_log": ("ignored", "log"),
    "sales_dw.tmp_load": ("ignored", "empty"),
    "sales_dw.fact_invoice_2019": ("ignored", "old"),
    "sales_dw.fact_invoice_bak_2023": ("ignored", "backup"),
    "sales_dw.fact_invoice": ("metric_source", None),
    "sales_dw.fact_invoice_line": ("metric_source", None),
    "sales_dw.fact_order": ("metric_source", None),
    "sales_dw.fact_order_line": ("metric_source", None),
    "sales_dw.fact_dispatch": ("metric_source", None),
    "sales_dw.fact_returns": ("metric_source", None),
    "public.ar_open_items": ("metric_source", None),
    "sales_dw.dim_customer": ("dimension", None),
    "sales_dw.dim_item": ("dimension", None),
    "sales_dw.dim_invoice_type": ("dimension", None),
    "public.dim_region": ("dimension", None),
    "erp_db.invoices": ("metric_source", None),
    "erp_db.invoice_lines": ("metric_source", None),
    "erp_db.credit_notes": ("metric_source", None),
    "erp_db.receivables": ("metric_source", None),
    "erp_db.bank_ledger": ("metric_source", None),
    "erp_db.cost_ledger": ("metric_source", None),
    "erp_db.customers": ("dimension", None),
    "erp_db.items": ("dimension", None),
}


@pytest.mark.parametrize(("key", "want"), sorted(EXPECTED.items()))
def test_named_tables(all_tables, key, want):
    got = classify(all_tables[key], TODAY)
    assert (got.use, got.reason) == want, key


FILLER_REASON = {"backup": "backup", "empty": "empty", "log": "log", "old": "old"}


def test_fillers(all_tables):
    """Backup, empty, log and old fillers are Ignored with that reason; ref and fact are used."""
    pools = [("erp_db", extras.ERP_FILLERS)] + [(s, pool) for s, pool in extras.DW_FILLERS.items()]
    checked = 0
    for schema, pool in pools:
        for name, kind in pool:
            t = all_tables.get(f"{schema}.{name}")
            if t is None:  # not every filler is loaded
                continue
            got = classify(t, TODAY)
            if kind in FILLER_REASON:
                assert (got.use, got.reason) == ("ignored", FILLER_REASON[kind]), name
            else:
                assert got.use in ("metric_source", "dimension"), name
            checked += 1
    assert checked > 70


def test_personal_columns_match_the_fixture(all_tables):
    """Exactly the generator's personal columns are found, by name, never by value."""
    want = {(s, t, c) for src, s, t, c in extras.PERSONAL if src != "gsheets"}
    got = set()
    for t in all_tables.values():
        for col, _kind in classify(t, TODAY).personal:
            got.add((t.schema, t.name, col))
    assert got == want, (got - want, want - got)


def test_customers_stays_a_dimension_with_two_personal_columns(all_tables):
    got = classify(all_tables["erp_db.customers"], TODAY)
    assert got.use == "dimension"
    assert {c for c, _ in got.personal} == {"contact_email", "contact_phone"}


@pytest.mark.parametrize(
    ("column", "people", "kind"),
    [
        ("email", False, "email"),
        ("contact_email", False, "email"),
        ("phone", False, "phone"),
        ("mobile_no", False, "phone"),
        ("pan", False, "pan"),
        ("pan_no", False, "pan"),
        ("aadhaar", False, "aadhaar"),
        ("bank_account", False, "bank_account"),
        ("ifsc", False, "ifsc"),
        ("address", False, "address"),
        ("dob", False, "dob"),
        ("date_of_birth", False, "dob"),
        ("salary", False, "salary"),
        ("ssn", False, "ssn"),
        ("ssn_last4", False, "ssn"),
        ("social_security_number", False, "ssn"),
        ("buyer_contact_name", False, "name"),
        ("sales_rep_name", False, "name"),
        ("buyer_name", False, "name"),
        ("full_name", False, "name"),
        ("name", True, "name"),
        ("name", False, None),  # a customer's or item's name is not personal data
        ("customer_name", False, None),
        # camelCase and PascalCase (0.61.9)
        ("customerEmail", False, "email"),
        ("contactEmail", False, "email"),
        ("userEmail", False, "email"),
        ("EmailID", False, "email"),
        ("eMail", False, "email"),
        ("phoneNumber", False, "phone"),
        ("mobileNumber", False, "phone"),
        ("ContactMobileNo", False, "phone"),
        ("dateOfBirth", False, "dob"),
        ("birthDate", False, "dob"),
        ("homeAddress", False, "address"),
        ("addressLine1", False, "address"),
        ("salaryAmount", False, "salary"),
        ("salary_amount", False, "salary"),
        ("grossPay", False, "salary"),
        ("bankAccountNumber", False, "bank_account"),
        ("panNumber", False, "pan"),
        ("PANNo", False, "pan"),
        ("aadhaarNumber", False, "aadhaar"),
        ("ssnLast4", False, "ssn"),
        ("EmployeeName", False, "name"),
        ("firstName", False, "name"),
        ("customerName", False, None),
        ("companyName", False, None),
        ("productName", False, None),
        ("panelCount", False, None),
        ("orderValue", False, None),
        ("iPhone units", False, None),
        ("GSTIN", False, None),
        ("company", False, None),
        ("gstin", False, None),
        ("panel_count", False, None),
        ("expand", False, None),
        # names people really use, and identity papers, cards and passwords (0.61.15)
        ("Mobile No.", False, "phone"),
        ("contact_number", False, "phone"),
        ("Contact No", False, "phone"),
        ("cellphone", False, "phone"),
        ("cellPhone", False, "phone"),
        ("emergency_contact", False, "phone"),
        ("pan_card_number", False, "pan"),
        ("aadhaar_card_no", False, "aadhaar"),
        ("birthdate", False, "dob"),
        ("salary_monthly", False, "salary"),
        ("ctc_per_annum", False, "salary"),
        ("net_pay", False, "salary"),
        ("passport_no", False, "passport"),
        ("passportNumber", False, "passport"),
        ("driving_licence_no", False, "id_card"),
        ("driver_license_number", False, "id_card"),
        ("voter_id", False, "id_card"),
        ("credit_card_number", False, "payment_card"),
        ("card_number", False, "payment_card"),
        ("cvv", False, "payment_card"),
        ("password", False, "password"),
        ("password_hash", False, "password"),
        ("acc_no", False, "bank_account"),
        ("iban", False, "bank_account"),
        ("contact_person", False, "name"),
        ("Contact Person Name", False, "name"),
        # business columns that look a little like them
        ("job_card_no", False, None),
        ("rate_card", False, None),
        ("credit_card", False, None),
        ("credit_card_sales", False, None),
        ("contact_count", False, None),
        ("contact_type", False, None),
        ("salary_expense", False, None),
        ("cell_no", False, None),
        ("licence_no", False, None),
        ("pin_code", False, None),
        ("passport_applications", False, None),
        ("voter_turnout", False, None),
    ],
)
def test_personal_kind(column, people, kind):
    assert personal_kind(column, people_table=people) == kind


def test_people_table_with_personal_columns_is_excluded():
    t = TableFacts(
        "hr",
        "staff_master",
        (Col("staff_id", "int"), Col("name", "text"), Col("phone", "text")),
        120,
        None,
    )
    got = classify(t, TODAY)
    assert got.use == "excluded"
    assert {c for c, _ in got.personal} == {"name", "phone"}


@pytest.mark.parametrize("table", ["EmployeeDetails", "tblStaff", "hrPayroll", "UserMaster"])
def test_a_people_table_named_in_camel_case_is_excluded(table):
    cols = (Col("Id", "int"), Col("Name", "text"), Col("phoneNumber", "text"))
    got = classify(TableFacts("dbo", table, cols, 120, None), TODAY)
    assert got.use == "excluded" and {c for c, _ in got.personal} == {"Name", "phoneNumber"}


def test_a_bare_name_beside_a_camel_case_contact_is_a_persons():
    cols = (Col("id", "int"), Col("name", "text"), Col("emailId", "text"), Col("city", "text"))
    got = classify(TableFacts("crm", "leads", cols, 120, None), TODAY)
    assert {c for c, _ in got.personal} == {"name", "emailId"}


def test_a_table_of_three_personal_kinds_and_little_else_is_excluded():
    cols = (Col("id", "int"), Col("email", "text"), Col("phone", "text"), Col("pan", "text"))
    assert classify(TableFacts("x", "leads", cols, 10, None), TODAY).use == "excluded"


def test_a_customer_list_with_three_personal_kinds_keeps_its_other_columns():
    """#393 (Sunny Oak): a customer list with the buyer's name, email and phone was excluded
    whole, losing region and channel. Only its personal columns are left out."""
    cols = (
        Col("customer_id", "text"),
        Col("customer_name", "text"),
        Col("channel", "text"),
        Col("region", "text"),
        Col("ship_state", "text"),
        Col("status", "text"),
        Col("payment_terms", "text"),
        Col("credit_limit", "decimal"),
        Col("buyer_contact_name", "text"),
        Col("buyer_email", "text"),
        Col("buyer_phone", "text"),
    )
    got = classify(TableFacts("erp", "customers", cols, 240, None), TODAY)
    assert got.use == "dimension"
    assert {c for c, _ in got.personal} == {"buyer_contact_name", "buyer_email", "buyer_phone"}
    assert len({k for _, k in got.personal}) == 3


def test_looks_like_rules(all_tables):
    from othor.connectors.classify import looks_like

    keys = set(all_tables)

    def label(k):
        t = all_tables[k]
        return looks_like(t, classify(t, TODAY), keys)

    assert label("sales_dw.fact_invoice") == "Invoice · amount, customer, region, date"
    assert label("public.employee") == "Names, phones, emails, PAN, bank account, addresses"
    assert label("sales_dw.fact_invoice_bak_2023") == "Backup of sales_dw.fact_invoice"
    assert label("public.stg_orders") == "Copy of sales_dw.fact_order"
    assert label("sales_dw.tmp_load") == "No rows"
    assert label("sales_dw.fact_invoice_2019") == "Old data · up to Mar 2019"


def test_mostly_personal_table_is_excluded():
    """scan_stress: id, name, phone. The name beside a bare phone is a person's."""
    cols = (Col("id", "int"), Col("name", "text"), Col("phone", "text"))
    got = classify(TableFacts("scan_stress", "t0042_vendor_personal_0042", cols, 120, None), TODAY)
    assert got.use == "excluded"
    assert {c for c, _ in got.personal} == {"name", "phone"}


@pytest.mark.parametrize(
    ("header", "kind"),
    [
        ("Salary (₹ L)", "salary"),
        ("CTC (₹)", "salary"),
        ("Phone (10 digits)", "phone"),
        ("PAN (as on the card", "pan"),
        ("Value (₹ L)", None),
        ("(₹)", None),
        ("Value (per phone)", None),
    ],
)
def test_a_headers_unit_or_note_does_not_hide_a_personal_column(header, kind):
    assert personal_kind(header, people_table=False) == kind


@pytest.mark.parametrize(
    ("column", "kind"),
    [
        ("api_key", "login_key"),
        ("apikey", "login_key"),
        ("stripeApiKey", "login_key"),
        ("access_key_id", "login_key"),
        ("access_token", "login_key"),
        ("accessToken", "login_key"),
        ("refresh_token_encrypted", "login_key"),
        ("token", "login_key"),
        ("secret", "login_key"),
        ("secret_key", "login_key"),
        ("client_secret", "login_key"),
        ("private_key", "login_key"),
        ("credentials", "login_key"),
        ("token_no", None),
        ("tokens", None),
        ("tokens_used", None),
        ("cost_per_token", None),
        ("customer_key", None),
        ("product_key", None),
        ("key", None),
        ("secretary", None),
    ],
)
def test_login_keys_are_left_out(column, kind):
    assert personal_kind(column, people_table=False) == kind


def test_a_business_table_with_login_keys_is_used_without_them():
    cols = (
        Col("store_id", "int"),
        Col("store_name", "text"),
        Col("region", "text"),
        Col("api_key", "text"),
        Col("access_token", "text"),
    )
    got = classify(TableFacts("erp", "stores", cols, 40, None), TODAY)
    assert got.use == "dimension"
    assert got.personal == (("api_key", "login_key"), ("access_token", "login_key"))
