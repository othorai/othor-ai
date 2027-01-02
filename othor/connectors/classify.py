# SPDX-License-Identifier: Apache-2.0
"""Default table use and personal-column detection (docs/05 "Scan").

Rules only, from names, types and statistics. Values are never read to decide anything:
a personal column is found by its name, and a table's use by its name, its column names and
types, its row count and the newest business date the statistics query returned.

The AI may later label what a table "looks like"; it never decides use or personal data.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field
from typing import Literal

from othor.connectors import sap

Use = Literal["metric_source", "dimension", "ignored", "excluded"]
# Scan reasons for Ignored (2k); the user's own reasons are in USER_REASONS.
ScanReason = Literal["empty", "backup", "staging", "log", "old", "not_needed"]
SCAN_REASONS: dict[str, str] = {
    "empty": "Empty",
    "backup": "Backup",
    "staging": "Staging copy",
    "log": "Log",
    "old": "Old data",
    "not_needed": "Not needed",
}
USER_REASONS: dict[str, str] = {
    "not_needed": "Not needed",
    "duplicate": "Duplicate of another table",
    "test_old": "Test or old data",
}

NUMERIC = frozenset({"int", "decimal", "float"})
TEMPORAL = frozenset({"date", "timestamp"})

# Audit columns say when a row was written, not when the business event happened.
AUDIT = re.compile(
    r"^(created|updated|modified|inserted|loaded|deleted|synced|changed)(_at|_on|_date|_ts|_time)?$"
    r"|^(last_)?(modified|updated)$|^etl_|^_"
)
KEYISH = re.compile(r"(^id$|_id$|_key$|_no$|_code$|_num$|^line_no$|_seq$)")

# --- personal columns -------------------------------------------------------------------
# Name-based only. Each pattern matches whole underscore-separated words; a name written
# customerEmail or CustomerEmail is read as customer_email too (`_forms`).
_PERSONAL: list[tuple[str, re.Pattern[str]]] = [
    ("email", re.compile(r"(^|_)e?_?mail(_id|_address)?($|_)|(^|_)email")),
    (
        "phone",
        re.compile(
            r"(^|_)(phone|mobile|mob|telephone|tel|whatsapp)(_no|_number)?($|_)"
            r"|(^|_)(cellphone|cell_number|contact_(no|number|num))$|^emergency_contact"
        ),
    ),
    ("pan", re.compile(r"(^|_)pan(_card)?(_no|_number|_num)?$")),
    ("aadhaar", re.compile(r"(^|_)(aadhaar|aadhar|adhaar|adhar|uid)(_card)?(_no|_number|_num)?$")),
    # Identity papers, payment cards and passwords (26 Dec 2026). A card only by its number and
    # only as a payment card: a job card, a rate card or a "credit card" payment mode is not one.
    ("passport", re.compile(r"(^|_)passport(_no|_number|_num|_id)?$")),
    (
        "id_card",
        re.compile(
            r"(^|_)(driving|drivers?)_licen[cs]e(_no|_number|_num)?$"
            r"|(^|_)voter(_id)?(_card)?(_no|_number|_num)$|(^|_)voter_id$"
        ),
    ),
    (
        "payment_card",
        re.compile(
            r"((^|_)(credit|debit|payment|atm|bank)_|^)card_(no|number|num)$|(^|_)(cvv|cvc)$"
        ),
    ),
    ("password", re.compile(r"(^|_)(password|passwd|pwd|passcode)(_hash|_salt|_encrypted|_enc)?$")),
    # Login keys a system keeps to sign in elsewhere (2 Jan 2027): API keys, tokens, secrets.
    # "tokens" (AI usage), a token number and "cost_per_token" are not.
    (
        "login_key",
        re.compile(
            r"(^|_)(api|secret|private|access|signing|encryption|auth|ssh)_?key(_id)?"
            r"(_hash|_encrypted|_enc|_value)?$"
            r"|(^|_)(api|access|refresh|auth|oauth|bearer|session|id|login|reset|device|push|fcm"
            r"|csrf|security|webhook|verification|invite)_?token(_hash|_encrypted|_enc|_value)?$"
            r"|^token$|(^|_)(client|api|app|webhook|shared|oauth|consumer)_?secret"
            r"(_hash|_encrypted|_enc|_value)?$|^secret$|(^|_)credentials?$"
        ),
    ),
    (
        "bank_account",
        re.compile(r"(^|_)(bank_)?(account|acct|acc|ac)_(no|number|num)$|^bank_account|(^|_)iban$"),
    ),
    ("ifsc", re.compile(r"(^|_)ifsc(_code)?$")),
    # US identifiers (the US sample company, 13 Dec 2026): a social security number, often kept
    # as its last four digits, and the individual taxpayer number
    ("ssn", re.compile(r"(^|_)(ssn|social_security|itin)(_no|_number|_last_?4)?$")),
    ("address", re.compile(r"(^|_)(address|addr|street)(_line)?(_?\d)?$|^(home|residential)_")),
    ("dob", re.compile(r"(^|_)(dob|date_of_birth|birth_date|birthdate|birthday)$")),
    (
        "salary",
        re.compile(
            r"(^|_)(salary|ctc|wage|wages|basic_pay|gross_pay|net_pay)"
            r"(_amount|_amt)?(_(monthly|annual|yearly|per_month|per_year|per_annum|pm|pa))?$"
        ),
    ),
    (
        "name",
        re.compile(
            r"^(full|first|last|middle|given|family|person|contact|employee|emp|staff|"
            r"father|mother|spouse|nominee)_?name$"
            # a person's name kept under a role: buyer_contact_name, sales_rep_name (US sample)
            r"|(^|_)(contact|buyer|rep)_name$|(^|_)contact_person(_name)?$|^surname$"
        ),
    ),
]
# A bare `name` is personal only in a table about people (a customer's name is a company).
_BARE_NAME = re.compile(r"^(name|names)$")
_NOTE = re.compile(r"\([^)]*\)?")  # a header's "(₹ L)", "(10 digits)"
_PEOPLE_TABLE = re.compile(
    r"(^|_)(employee|employees|emp|staff|contact|contacts|person|persons|people|"
    r"user|users|member|members|payroll|hr)($|_)"
)


# customerEmail → customer|Email, PANNumber → PAN|Number; "iPhone" is a product, not a phone
_CAMEL = re.compile(r"(?<=[a-z0-9])(?<!i(?=Phone))(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _forms(name: str) -> tuple[str, ...]:
    """A name as it stands, and with its capitals read as word breaks (0.61.9). Both are tried,
    so splitting only ever finds more: "eMail" and "FirstName" stay what they were."""
    n = name.strip()
    return tuple(dict.fromkeys((n.lower(), _CAMEL.sub("_", n).lower())))


def is_people_table(name: str) -> bool:
    return any(_PEOPLE_TABLE.search(n) for n in _forms(name))


def is_bare_contact(name: str) -> bool:
    """A bare phone or email, the sign that a bare `name` beside it is a person's."""
    return any(_BARE_CONTACT.match(n) for n in _forms(name))


def _shared_kind(column: str, *, people_table: bool) -> str | None:
    """The shared name rules (every source). The SAP pack only adds to them."""
    for form in _forms(column):
        c = form.replace(" ", "_").replace("-", "_")
        if _BARE_NAME.match(c):
            return "name" if people_table else None
        for kind, pat in _PERSONAL:
            if pat.search(c):
                return kind
    return None


def personal_kind(column: str, *, people_table: bool) -> str | None:
    """A personal column by name: the shared rules first, then SAP's own column names (the SAP
    pack, 12 Dec 2026). An addition only: what the shared rules call personal stays personal,
    with the same kind (tests/unit/connectors/test_sap_pack.py checks it can't loosen them).
    A spreadsheet header's unit or note is read past: "Salary (₹ L)" is a salary."""
    found = _shared_kind(column, people_table=people_table) or sap.personal_column(column)
    if found is None and "(" in column:
        bare = _NOTE.sub(" ", column).strip()
        return personal_kind(bare, people_table=people_table) if bare else None
    return found


# --- table use --------------------------------------------------------------------------
_BACKUP = re.compile(r"(_bak|_backup|_copy|_old|_archive)(_|$)|^(bak|backup|copy)_")
_TEMP = re.compile(r"^(tmp|temp|scratch)(_|$)|_tmp$")
_STAGING = re.compile(r"^(stg|stage|staging)_|_(stg|staging)$")
_LOG = re.compile(r"(^|_)(log|logs|audit|errors|history_log)$|^(dq|log|audit)_|_log_")
_OLD = re.compile(r"^old_|_old_")
_YEAR = re.compile(r"(?:^|_)((?:19|20)\d\d)(?:$|_)")
_DIM = re.compile(r"^(dim|d|lkp|lookup|ref|master)_|_(master|lookup|types?|codes?)$")
_FACT = re.compile(r"^(fact|f|fct|agg)_")
_LINES = re.compile(r"_(line|lines|items|details)$")
_LABEL = re.compile(r"(name|desc|description|label|title|category|segment|region|family)$")
SMALL_LIST = 100  # rows; a short list with codes or labels is a breakdown
OLD_AFTER_DAYS = 730  # newest business date older than this → Old data


@dataclass(frozen=True)
class Col:
    name: str
    kind: str  # int · decimal · float · text · date · timestamp · bool · other

    @property
    def is_audit(self) -> bool:
        return bool(AUDIT.search(self.name.lower()))

    @property
    def is_measure(self) -> bool:
        return self.kind in NUMERIC and not KEYISH.search(self.name.lower())

    @property
    def is_business_date(self) -> bool:
        return self.kind in TEMPORAL and not self.is_audit


@dataclass(frozen=True)
class TableFacts:
    schema: str
    name: str
    columns: tuple[Col, ...]
    row_count: int
    newest_date: dt.date | None = None  # newest non-audit date, from the statistics query


@dataclass(frozen=True)
class Sorted:
    use: Use
    reason: str | None = None
    personal: tuple[tuple[str, str], ...] = field(default=())  # (column, kind)


_BARE_CONTACT = re.compile(r"^(phone|mobile|email|e_mail|email_id|phone_no|mobile_no)$")


def personal_columns(t: TableFacts) -> tuple[tuple[str, str], ...]:
    # A bare `name` beside a bare phone or email is a person's name; in a customers table with
    # `contact_email` it is the company's name.
    names = [c.name for c in t.columns]
    whole = sap.is_personal_table(t.name, names)  # SAP's tables about people: every column
    people = whole or is_people_table(t.name) or any(is_bare_contact(c.name) for c in t.columns)
    found = []
    for c in t.columns:
        k = (
            personal_kind(c.name, people_table=people)
            or sap.personal_in_table(t.name, names, c.name)
            or ("person" if whole else None)
        )
        if k:
            found.append((c.name, k))
    return tuple(found)


def classify(t: TableFacts, today: dt.date) -> Sorted:
    """Default use. Excluded is set only here (only the scan can exclude)."""
    name = t.name.lower()
    personal = personal_columns(t)
    # a login key is left out but says nothing of people: a stores table with two stays a stores
    # table, and is used without them
    keys = {c for c, k in personal if k == "login_key"}
    non_key = [c for c in t.columns if not KEYISH.search(c.name.lower()) and c.name not in keys]
    about = len(personal) - len(keys)
    mostly_personal = bool(about) and bool(non_key) and about * 2 >= len(non_key)
    # SAP pack: a known SAP document or ledger table (invoices carry the customer's name and
    # address) is used without its personal columns; they are still left out
    sap_doc = sap.is_business_table(t.name, [c.name for c in t.columns])
    people = is_people_table(t.name) or sap.is_personal_table(t.name)
    # #393 (14 Dec 2026): three kinds of personal data no longer exclude a business table whole
    # (a customer list with the buyer's name, email and phone keeps its region and channel);
    # its personal columns are still left out. A table that is mostly personal still is.
    if personal and (people or (not sap_doc and mostly_personal)):
        return Sorted("excluded", None, personal)

    def ignored(reason: str) -> Sorted:
        return Sorted("ignored", reason, personal)

    if t.row_count == 0:
        return ignored("empty")
    if _BACKUP.search(name) or _TEMP.search(name):
        return ignored("backup")
    if _STAGING.search(name):
        return ignored("staging")
    if _LOG.search(name):
        return ignored("log")
    year = _YEAR.search(name)
    if _OLD.search(name) or (year and int(year.group(1)) <= today.year - 2):
        return ignored("old")
    if t.newest_date and (today - t.newest_date).days > OLD_AFTER_DAYS:
        return ignored("old")

    measures = [c for c in t.columns if c.is_measure]
    dated = any(c.is_business_date for c in t.columns)
    labels = [
        c
        for c in t.columns
        if c.kind == "text"
        and (_LABEL.search(c.name.lower()) or c.name.lower() in ("code", "label"))
    ]
    if sap_doc and measures and dated:  # an SAP document or ledger, however few its rows
        return Sorted("metric_source", None, personal)
    if _DIM.search(name):
        return Sorted("dimension", None, personal)
    if _FACT.search(name) and measures:
        return Sorted("metric_source", None, personal)
    if t.row_count < SMALL_LIST and labels:
        return Sorted("dimension", None, personal)
    if measures and (dated or _LINES.search(name)):
        return Sorted("metric_source", None, personal)
    if labels or any(c.kind == "text" and KEYISH.search(c.name.lower()) for c in t.columns):
        return Sorted("dimension", None, personal)
    return ignored("not_needed")


def stable_key(schema: str, table: str) -> str:
    """Stable across scans and renames of nothing else: the table's qualified name."""
    return hashlib.sha256(f"{schema}.{table}".encode()).hexdigest()[:16]


def schema_fingerprint(tables: list[TableFacts]) -> str:
    """Changes when a table or column is added, removed, renamed or retyped."""
    h = hashlib.sha256()
    for t in sorted(tables, key=lambda x: (x.schema, x.name)):
        h.update(f"{t.schema}.{t.name}(".encode())
        for c in t.columns:
            h.update(f"{c.name}:{c.kind},".encode())
        h.update(b")")
    return h.hexdigest()[:12]


# --- "Looks like" (rules) ---------------------------------------------------------------
# The fallback label under the AI one (docs/06): built from names only.
_STRIP_PREFIX = re.compile(r"^(fact|dim|f|d|fct|agg|stg|tmp|lkp|ref)_")
_NOTABLE = re.compile(
    r"(amount|value|net|gross|total|qty|quantity|mtrs|metres|meters|rate|price|cost|balance|"
    r"debit|credit|customer|region|item|plant|segment|category|family|owner|stage|status|"
    r"uom|reason|currency|date)"
)
PERSONAL_LABEL = {
    "name": "Names",
    "phone": "phones",
    "email": "emails",
    "pan": "PAN",
    "aadhaar": "Aadhaar",
    "bank_account": "bank account",
    "ifsc": "IFSC",
    "address": "addresses",
    "dob": "dates of birth",
    "salary": "salaries",
    "ssn": "social security numbers",
    "passport": "passport numbers",
    "id_card": "identity card numbers",
    "payment_card": "card numbers",
    "password": "passwords",
    "login_key": "login keys",
    "tax_id": "tax numbers",
    "person": "personal records",
}


def _stem(name: str) -> str:
    """fact_orders, orders, order → order (to find what a backup or staging table copies)."""
    n = _STRIP_PREFIX.sub("", name.lower())
    return n[:-1] if n.endswith("s") else n


def _words(name: str) -> str:
    return name.replace("_", " ").strip()


def _column_word(col: str) -> str:
    c = col.lower()
    for word, pat in (
        ("amount", r"amount|net_value|^value$|gross|_value$"),
        ("qty", r"qty|quantity"),
        ("metres", r"mtrs|metres|meters"),
        ("date", r"date$|_on$"),
        ("customer", r"^customer"),
        ("region", r"region"),
        ("item", r"^item"),
        ("rate", r"rate$"),
    ):
        if re.search(pat, c):
            return word
    c = re.sub(r"_(id|key|code|no|name|desc)$", "", c)
    return _words(c)


def personal_label(personal: tuple[tuple[str, str], ...]) -> str:
    kinds = list(dict.fromkeys(k for _, k in personal))
    words = [PERSONAL_LABEL.get(k, k) for k in kinds]
    text = ", ".join(words)
    return text[:1].upper() + text[1:]


ACRONYMS = {
    "ar",
    "ap",
    "gst",
    "tds",
    "grn",
    "crm",
    "erp",
    "sku",
    "po",
    "fx",
    "hr",
    "mis",
    "gl",
    "id",
    "kpi",
    "dso",
}


def sentence(words: str) -> str:
    """'ar open items' → 'AR open items': first letter up, known acronyms in capitals."""
    out = [w.upper() if w in ACRONYMS else w for w in words.split(" ")]
    if out and out[0] and not out[0].isupper():
        out[0] = out[0][:1].upper() + out[0][1:]
    return " ".join(out)


def looks_like(t: TableFacts, s: Sorted, base_tables: set[str] | None = None) -> str:
    """'Invoices · amount, customer, region, date', 'Backup of sales_dw.fact_invoice', …"""
    if s.use == "excluded":
        return personal_label(s.personal)
    if s.use == "ignored":
        if s.reason == "empty":
            return "No rows"
        if s.reason in ("backup", "staging"):
            base = re.sub(
                r"(_bak|_backup|_copy|_old)(_\d{4})?$|^(stg|stage|staging|tmp)_", "", t.name.lower()
            )
            # same schema first, then the rest of the source
            for cand in sorted(
                base_tables or (), key=lambda c: (not c.startswith(t.schema + "."), c)
            ):
                short = cand.split(".")[-1]
                if short != t.name.lower() and _stem(short) == _stem(base):
                    kind = "Backup" if s.reason == "backup" else "Copy"
                    return f"{kind} of {cand}"
            return "Backup or temporary copy" if s.reason == "backup" else "Staging copy"
        if s.reason == "log":
            return "Log · timestamps and events"
        if s.reason == "old":
            return f"Old data · up to {t.newest_date:%b %Y}" if t.newest_date else "Old data"
    sap_noun = sap.plain_table(t.name, [c.name for c in t.columns])
    noun = sap_noun or sentence(_words(_STRIP_PREFIX.sub("", t.name.lower())))
    personal = {p for p, _ in s.personal}
    words: list[str] = []
    for c in t.columns:
        if sap_noun is not None:  # SAP's column names in words ("DocTotal" → "amount")
            w = sap.column_word(c.name) if c.name not in personal else None
            if w and w not in words:
                words.append(w)
            continue
        if c.is_audit or c.name in personal or not _NOTABLE.search(c.name.lower()):
            continue
        w = _column_word(c.name)
        if w not in words:
            words.append(w)
    # amounts first, then what to split by, then the date (as on the scan boards)
    words.sort(key=lambda w: 0 if w in _MEASURE_WORDS else 2 if w == "date" else 1)
    picked = words[:4] if "date" not in words[4:] else [*words[:3], "date"]
    return f"{noun} · {', '.join(picked)}" if picked else noun


_MEASURE_WORDS = {
    "amount",
    "qty",
    "metres",
    "rate",
    "price",
    "cost",
    "balance",
    "debit",
    "credit",
    "total",
    "value",
}


def blank_personal(
    grid: list[list[str]], *, tab: str = "", top: int = 50
) -> tuple[list[list[str]], tuple[str, ...]]:
    """An uploaded spreadsheet's grid with every personal column's cells blanked below its header,
    before anything reads the values (non-negotiable 3; uploads, 17 Nov 2026). A header is found
    by name only; the header text stays so the shape is still seen. Returns the new grid and the
    personal headers found.

    As strict as a Google Sheets tab (`sheets/personal.py`; owner, 24 Dec 2026): the tab's own
    name counts (a bare "Name" in a tab called Staff is a person's), SAP's tables about people
    are left out whole, and a header is looked for as far down as a tab's can be set, 50 rows.
    From the 16th row on, a name counts only in a row that looks like a header, one at least half
    as full as the fullest. "Total" keeps its word: it marks a row to leave out."""
    from othor.connectors.sheets.detect import _TOTAL

    rows = [[str(c).strip() for c in row] for row in grid[:top]]
    fill = [sum(1 for v in row if v) for row in rows]
    fullest = max(fill, default=0)
    # "Staff list" or "staff.csv" is a tab about people, as "staff_list" is
    named = re.sub(r"[^A-Za-z0-9]+", "_", re.sub(r"\.\w{1,5}$", "", tab))
    whole = any(sap.is_personal_table(n) for n in (tab, named))
    people = (
        whole
        or any(is_people_table(n) for n in (tab, named))
        or any(is_bare_contact(v) for row in rows for v in row)
    )
    found: dict[int, tuple[int, str]] = {}
    for r, row in enumerate(rows):
        header = fill[r] >= 2 and 2 * fill[r] >= fullest
        if r >= 15 and not header:
            continue
        names = [v for v in row if v]
        for c, text in enumerate(row):
            if not text or c in found:
                continue
            if (
                (whole and header)
                or personal_kind(text, people_table=people)
                or sap.personal_in_table(tab, names, text)
            ):
                found[c] = (r, text)
    if not found:
        return grid, ()
    out = []
    for r, row in enumerate(grid):
        new = list(row)
        for c, (hr, _h) in found.items():
            if r > hr and c < len(new):
                m = _TOTAL.match(str(new[c]))
                new[c] = m.group(0).strip() if m else ""
        out.append(new)
    return out, tuple(h for _r, h in sorted(found.values()))
