# SPDX-License-Identifier: Apache-2.0
"""The SAP pack (Step A of the SAP connector plan, owner 12 Dec 2026): SAP's tables read through a
database connector Othor AI already ships. SAP Business One on SQL Server is read by the SQL
Server connector; an S/4HANA or ECC database that runs on SQL Server or Oracle, or a reporting
copy of one, is read by those connectors. No new driver: SAP HANA is Step B.

Code only, from names (rule 4: no model is needed for any of it):
- recognise SAP Business One (OINV, ORIN, OCRD, OITM, OJDT …) or S/4HANA / ECC (ACDOCA, VBRK,
  BKPF …) from the scanned table names, and give its tables plain names;
- SAP's personal tables and columns, which the generic name rules miss (CardName, Cellular,
  E_Mail, LicTradNum, NAME1, STRAS, TELF1, the HR tables …). These only ever add to the shared
  rules in `classify` (rule 3): a column personal by the shared rules stays personal;
- the Business Model drafts for Business One's sales, money owed, orders and stock (rule 6:
  drafts until the owner applies them; rule 1: every value is computed by SQL from them).

Customer names are left out even for business customers (CardName, NAME1): breakdowns use
codes (CardCode, KUNNR), and the owner can name the top ones by hand.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Literal

Product = Literal["b1", "s4"]

PRODUCT_LABEL: dict[str, str] = {
    "b1": "SAP Business One",
    "s4": "SAP S/4HANA or ECC",
}

# --- tables, with plain names ---------------------------------------------------------------
# Business One (SDK table reference 10.0): document headers O*, their lines *1
B1_TABLES: dict[str, str] = {
    "oinv": "Sales invoices",
    "inv1": "Sales invoice lines",
    "orin": "Customer credit notes",
    "rin1": "Customer credit note lines",
    "ordr": "Sales orders",
    "rdr1": "Sales order lines",
    "odln": "Deliveries",
    "dln1": "Delivery lines",
    "orct": "Payments received",
    "rct2": "Payments received by invoice",
    "opch": "Purchase invoices",
    "pch1": "Purchase invoice lines",
    "orpc": "Supplier credit notes",
    "rpc1": "Supplier credit note lines",
    "ovpm": "Payments made",
    "oitm": "Items",
    "oitw": "Stock by warehouse",
    "oinm": "Stock movements",
    "oivl": "Stock movement values",
    "owhs": "Warehouses",
    "ojdt": "Journal entries",
    "jdt1": "Journal lines",
    "oact": "Accounts",
    "ocrd": "Business partners",
    "oslp": "Sales staff",
    "ocrg": "Business partner groups",
    "oitb": "Item groups",
}
# S/4HANA and ECC (the same names in both, compatibility views in S/4)
S4_TABLES: dict[str, str] = {
    "acdoca": "Universal journal",
    "bkpf": "Journal entry headers",
    "bseg": "Journal entry lines",
    "vbrk": "Billing documents",
    "vbrp": "Billing document lines",
    "vbak": "Sales orders",
    "vbap": "Sales order lines",
    "likp": "Deliveries",
    "lips": "Delivery lines",
    "bsid": "Open customer items",
    "bsad": "Cleared customer items",
    "bsik": "Open supplier items",
    "bsak": "Cleared supplier items",
    "ekko": "Purchase orders",
    "ekpo": "Purchase order lines",
    "matdoc": "Stock movements",
    "mard": "Stock by storage place",
    "mara": "Materials",
    "makt": "Material descriptions",
    "kna1": "Customers",
    "lfa1": "Suppliers",
    "t001": "Company codes",
    "t001w": "Plants",
}
# The tables a product is told apart by: Business One's invoices and partners; S/4's journal
_B1_SIGN = ("oinv", "ocrd", "ojdt")
_S4_SIGN = ("acdoca", "bkpf", "vbrk", "kna1")
# a B1 table has DocEntry or a code key beside its known name; an S/4 one has the client column
_B1_KEYS = frozenset(
    {"docentry", "cardcode", "itemcode", "transid", "acctcode", "slpcode", "whscode"}
)
_S4_KEYS = frozenset({"mandt", "rclnt"})


def product(table_names: Iterable[str]) -> Product | None:
    """Business One or S/4HANA / ECC, from a source's table names (two of a product's signature
    tables). None for anything else: a database with one table called `oinv` is not SAP."""
    names = {n.lower() for n in table_names}
    if sum(1 for t in _B1_SIGN if t in names) >= 2:
        return "b1"
    if sum(1 for t in _S4_SIGN if t in names) >= 2:
        return "s4"
    return None


def label(table_names: Iterable[str]) -> str | None:
    p = product(table_names)
    return PRODUCT_LABEL[p] if p else None


def table_product(name: str, columns: Iterable[str]) -> Product | None:
    """Which SAP product a single table belongs to, from its name and its key columns: OINV
    with DocEntry is Business One's; VBRK with MANDT is S/4's. Used where only the table is
    known (the scan sorts one table at a time)."""
    n = name.lower()
    cols = {c.lower() for c in columns}
    if (n in B1_TABLES or _B1_PERSONAL_TABLES.match(n)) and cols & _B1_KEYS:
        return "b1"
    if (n in S4_TABLES or _S4_PERSONAL_TABLES.match(n)) and cols & _S4_KEYS:
        return "s4"
    return None


def plain_table(name: str, columns: Iterable[str]) -> str | None:
    """A known SAP table's plain name ("Sales invoices"), else None."""
    p = table_product(name, columns)
    if p == "b1":
        return B1_TABLES.get(name.lower())
    if p == "s4":
        return S4_TABLES.get(name.lower())
    return None


# SAP's column names in words, for a table's "looks like" label ("Sales invoices · amount, tax,
# customer, date"); a column not listed says nothing in the label
_COLUMN_WORDS: dict[str, str] = {
    "doctotal": "amount",
    "linetotal": "amount",
    "transvalue": "value",
    "hsl": "amount",
    "netwr": "amount",
    "dmbtr": "amount",
    "wrbtr": "amount",
    "vatsum": "tax",
    "mwsbk": "tax",
    "debit": "debit",
    "credit": "credit",
    "quantity": "qty",
    "onhand": "qty",
    "fkimg": "qty",
    "kwmeng": "qty",
    "menge": "qty",
    "cardcode": "customer",
    "kunnr": "customer",
    "kunag": "customer",
    "lifnr": "supplier",
    "itemcode": "item",
    "matnr": "item",
    "whscode": "warehouse",
    "warehouse": "warehouse",
    "werks": "plant",
    "bukrs": "company code",
    "slpcode": "salesperson",
    "docdate": "date",
    "refdate": "date",
    "fkdat": "date",
    "budat": "date",
    "erdat": "date",
}


def column_word(column: str) -> str | None:
    return _COLUMN_WORDS.get(column.lower())


# Tables about the parties themselves (partners, customers, suppliers, sales staff): mostly
# names and contact details, so the shared rules exclude them whole like any table about people;
# the owner can still choose "Use without personal columns" for their codes and groups
_PARTY_TABLES = frozenset({"ocrd", "oslp", "kna1", "lfa1"})


def is_business_table(name: str, columns: Iterable[str]) -> bool:
    """A known SAP document or ledger table (not a personal or party one). Its personal columns
    are never read, but the table itself is used without them: an invoice table that carries the
    customer's name and address is still the invoice table."""
    return (
        plain_table(name, columns) is not None
        and name.lower() not in _PARTY_TABLES
        and not is_personal_table(name, columns)
    )


# --- personal data --------------------------------------------------------------------------
# Whole tables about people: every column is personal, so nothing in them is read
_B1_PERSONAL_TABLES = re.compile(r"^(ocpr|crd1|ohem|hem\d+|ousr|ohps|ohed)$")
_S4_PERSONAL_TABLES = re.compile(r"^(adrc|adr\d+|pa\d{4}|hrp\d{4}|pcl\d|but000|but020|but021)$")

# Columns personal wherever they appear: SAP's own names, too particular to mean anything else
ANYWHERE: dict[str, str] = {
    # Business One: partners (OCRD), documents (OINV …), sales staff (OSLP)
    "cardname": "name",
    "cardfname": "name",
    "cntctprsn": "name",
    "slpname": "name",
    "e_mail": "email",
    "phone1": "phone",
    "phone2": "phone",
    "cellular": "phone",
    "mobil": "phone",
    "lictradnum": "tax_id",
    "vatiduncmp": "tax_id",
    "addid": "tax_id",
    "mailaddres": "address",
    "mailzipcod": "address",
    "address2": "address",
    "address3": "address",
    "dflaccount": "bank_account",
    "dfliban": "bank_account",
    # S/4HANA and ECC: customers (KNA1), suppliers (LFA1), bank details (KNBK, LFBK)
    "name1": "name",
    "name2": "name",
    "name3": "name",
    "name4": "name",
    "stras": "address",
    "ort01": "address",
    "ort02": "address",
    "pstlz": "address",
    "pfach": "address",
    "telf1": "phone",
    "telf2": "phone",
    "telfx": "phone",
    "telx1": "phone",
    "smtp_addr": "email",
    "stcd1": "tax_id",
    "stcd2": "tax_id",
    "stcd3": "tax_id",
    "stcd4": "tax_id",
    "stcd5": "tax_id",
    "stceg": "tax_id",
    "bankn": "bank_account",
    "bankl": "bank_account",
    "iban": "bank_account",
    "koinh": "name",
}
# Columns personal only in an SAP table: plain words elsewhere ("block", "city")
IN_SAP_TABLE: dict[str, str] = {
    "address": "address",
    "block": "address",
    "building": "address",
    "streetno": "address",
    "street": "address",
    "zipcode": "address",
    "city": "address",
    "county": "address",
    "fax": "phone",
    "pager": "phone",
    "email": "email",
    "telx2": "phone",
}


def is_personal_table(name: str, columns: Iterable[str] = ()) -> bool:
    """A table about people (contact persons, addresses, employees, users, HR, payroll). Named
    tables only: these names are SAP's, and a table so named is left whole."""
    del columns  # the name is enough: being strict here costs a table, never a person's data
    n = name.lower()
    return bool(_B1_PERSONAL_TABLES.match(n) or _S4_PERSONAL_TABLES.match(n))


def personal_column(column: str) -> str | None:
    """An SAP personal column by name, wherever it appears (the anywhere list)."""
    return ANYWHERE.get(column.strip().lower())


def personal_in_table(name: str, columns: Iterable[str], column: str) -> str | None:
    """An SAP personal column of a known SAP table: the anywhere list, then the SAP-table list."""
    cols = list(columns)
    c = column.strip().lower()
    if c in ANYWHERE:
        return ANYWHERE[c]
    if table_product(name, cols) is not None:
        return IN_SAP_TABLE.get(c)
    return None


# --- Business Model drafts (Business One) ---------------------------------------------------
# Every draft names its table and columns by what the scan found (the catalog's own spelling).
# Cancelled documents are left out: B1 marks the cancelled one 'Y' and the cancelling one 'C'.
# Amounts are in the company's local currency (DocTotal, VatSum); foreign-currency columns
# (…FC) are not used.


def _col(t: Any, name: str) -> str | None:
    c = t.column(name)
    if c is None or c.personal:
        return None
    return str(c.name)


def _has(t: Any, *names: str) -> bool:
    return all(_col(t, n) is not None for n in names)


def b1_tables(cat: Any) -> dict[str, Any]:
    """The Business One tables of a catalog, by lower-case name, from the source the pack
    recognises (the first such source by name, so the same catalog gives the same drafts)."""
    by_source: dict[str, dict[str, Any]] = {}
    for t in cat.tables.values():
        by_source.setdefault(t.source_name, {})[t.name.lower()] = t
    for src in sorted(by_source):
        tables = by_source[src]
        if product(tables) != "b1":
            continue
        return {
            n: t
            for n, t in tables.items()
            if table_product(t.name, [c.name for c in t.columns.values()]) == "b1"
        }
    return {}


def _ref(t: Any) -> dict[str, str]:
    return {"source": t.source_name, "schema": t.schema, "table": t.name}


def _c(name: str) -> dict[str, Any]:
    return {"col": name}


def _cc(t: Any, name: str) -> dict[str, Any]:
    """A column the caller has checked is there and not personal (`_has`)."""
    col = _col(t, name)
    if col is None:
        raise KeyError(name)
    return _c(col)


def _lit(v: Any) -> dict[str, Any]:
    return {"lit": v}


def _op(o: str, *args: Any) -> dict[str, Any]:
    return {"op": o, "args": list(args)}


def _net(t: Any) -> dict[str, Any]:
    """Document total before tax: DocTotal − VatSum (VatSum empty counts as no tax)."""
    total, vat = _col(t, "DocTotal"), _col(t, "VatSum")
    return _op(
        "-", _c(total or "DocTotal"), {"fn": "coalesce", "args": [_c(vat or "VatSum"), _lit(0)]}
    )


def _not_cancelled(t: Any, column: str = "CANCELED") -> list[dict[str, Any]]:
    c = _col(t, column)
    return [_op("=", _c(c), _lit("N"))] if c else []


PACK_RULE = "SAP Business One pack"


def b1_drafts(cat: Any) -> list[dict[str, Any]]:
    """The Business One drafts as (key, body, rule) dicts, in the order shown. Each is drafted
    only when its tables and columns are in the scan and none of them is personal."""
    tables = b1_tables(cat)
    out: list[dict[str, Any]] = []

    def add(key: str, rule: str, **body: Any) -> None:
        out.append(
            {"key": key, "rule": f"{PACK_RULE} · {rule}", "body": {"status": "active", **body}}
        )

    inv, rin = tables.get("oinv"), tables.get("orin")
    sales = inv is not None and _has(inv, "DocTotal", "VatSum", "DocDate")
    if sales:
        add(
            "invoiced_value",
            "sales invoices before tax by invoice date, cancelled ones left out",
            name="Invoiced sales",
            description="Sales invoices before tax, by invoice date. Cancelled invoices are "
            "left out.",
            area="Sales",
            family="net_revenue",
            variant="invoiced",
            table=_ref(inv),
            measure={"agg": "sum", "expr": _net(inv)},
            date=_col(inv, "DocDate"),
            filters=_not_cancelled(inv),
            grain="month",
            unit="inr",
            kind="flow",
        )
    credit = rin is not None and _has(rin, "DocTotal", "VatSum", "DocDate")
    if credit:
        add(
            "credit_note_value",
            "customer credit notes before tax by date, cancelled ones left out",
            name="Credit notes",
            description="Credit notes to customers before tax, by date. Cancelled ones are "
            "left out.",
            area="Sales",
            family="net_revenue",
            variant="credit_notes",
            table=_ref(rin),
            measure={"agg": "sum", "expr": _net(rin)},
            date=_col(rin, "DocDate"),
            filters=_not_cancelled(rin),
            grain="month",
            unit="inr",
            kind="flow",
        )
    if sales:
        parts = [{"metric": "invoiced_value"}]
        if credit:
            parts.append({"metric": "credit_note_value", "missing": "zero"})
        add(
            "net_revenue",
            "invoiced sales minus credit notes",
            name="Net revenue",
            description="Invoiced sales minus credit notes, before tax"
            if credit
            else "Invoiced sales before tax",
            area="Sales",
            family="net_revenue",
            formula=_op("-", *parts) if credit else parts[0],
            grain="month",
            unit="inr",
            headline=True,
        )

    # money customers owe, as of any day: the customers' lines of the journal (debits less
    # credits) from invoices (13), credit notes (14) and payments received (24). Rebuilt
    # exactly for any past day, unlike the invoices' paid-to-date, which is today's only.
    jdt = tables.get("jdt1")
    if jdt is not None and _has(
        jdt, "Debit", "Credit", "RefDate", "ShortName", "Account", "TransType"
    ):
        as_of = {"param": "as_of"}
        add(
            "receivables_open",
            "customers' journal lines from invoices, credit notes and payments received",
            name="Open receivables",
            description="What customers owe on the day: their invoices, less credit notes "
            "and payments received",
            area="Collections",
            family="receivables",
            variant="open",
            table=_ref(jdt),
            measure={
                "agg": "sum",
                "expr": _op("-", _cc(jdt, "Debit"), _cc(jdt, "Credit")),
            },
            filters=[
                _op("<=", _cc(jdt, "RefDate"), as_of),
                _op("<>", _cc(jdt, "ShortName"), _cc(jdt, "Account")),
                _op("in", _cc(jdt, "TransType"), _lit("13"), _lit("14"), _lit("24")),
            ],
            grain="day",
            unit="inr",
            kind="snapshot",
        )
        if sales:
            add(
                "days_to_get_paid",
                "open receivables ÷ net revenue × days in the month",
                name="Days to get paid",
                description="Open receivables ÷ net revenue × days in the period",
                area="Collections",
                family="receivables",
                formula=_op(
                    "*",
                    _op("/", {"metric": "receivables_open"}, {"metric": "net_revenue"}),
                    {"fn": "days_in_period", "args": []},
                ),
                grain="month",
                unit="days",
            )

    rct = tables.get("orct")
    if rct is not None and _has(rct, "DocTotal", "DocDate"):
        filters = _not_cancelled(rct, "Canceled")
        if _col(rct, "DocType"):
            filters.append(_op("=", _cc(rct, "DocType"), _lit("C")))
        add(
            "collections",
            "payments received from customers by date, cancelled ones left out",
            name="Collections",
            description="Payments received from customers, by date",
            area="Collections",
            table=_ref(rct),
            measure={"agg": "sum", "expr": _cc(rct, "DocTotal")},
            date=_col(rct, "DocDate"),
            filters=filters,
            grain="week",
            unit="inr",
            kind="flow",
        )

    rdr = tables.get("ordr")
    if rdr is not None and _has(rdr, "DocTotal", "VatSum", "DocDate"):
        add(
            "orders_value",
            "sales orders before tax by order date, cancelled ones left out",
            name="Orders booked",
            description="Sales orders before tax, by order date. Cancelled orders are left out.",
            area="Sales",
            table=_ref(rdr),
            measure={"agg": "sum", "expr": _net(rdr)},
            date=_col(rdr, "DocDate"),
            filters=_not_cancelled(rdr),
            grain="month",
            unit="inr",
            kind="flow",
        )

    # stock value on any day: the running total of every movement's value up to that day
    inm = tables.get("oinm")
    if inm is not None and _has(inm, "TransValue", "DocDate"):
        add(
            "stock_value",
            "every stock movement's value up to the day",
            name="Stock value",
            description="Value of stock on hand on the day, from every stock movement",
            area="Operations",
            table=_ref(inm),
            measure={"agg": "sum", "expr": _cc(inm, "TransValue")},
            filters=[_op("<=", _cc(inm, "DocDate"), {"param": "as_of"})],
            grain="month",
            unit="inr",
            kind="snapshot",
        )
    return out


def drafted_tables(cat: Any) -> set[str]:
    """`source.schema.table` of every Business One table the pack knows: the generic per-table
    drafts leave them to the pack (no "OINV · count" beside Net revenue)."""
    return {f"{t.source_name}.{t.schema}.{t.name}" for t in b1_tables(cat).values()}
