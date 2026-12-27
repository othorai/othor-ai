# SPDX-License-Identifier: Apache-2.0
"""Personal columns under names the earlier rules missed (0.61.15).

contact_number, cellphone, pan_card_number, birthdate, salary_monthly, contact_person, and
identity papers, payment card numbers and passwords weren't recognised as personal. New scans
recognise them; this flags the columns earlier scans kept, clears their statistics, and clears
what a Google Sheets tab's shape holds of them (total, count of different values, newest date,
kept rows). From here the compiler refuses them, without waiting for a scan.

The name rules are frozen here as they stood, so the migration never changes meaning. Data only;
running it again changes nothing. The downgrade has nothing to put back.

Revision ID: 0062_personal_names
Revises: 0061_code_browser
Create Date: 2026-12-26
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0062_personal_names"
down_revision = "0061_code_browser"
branch_labels = None
depends_on = None

CAMEL = re.compile(r"(?<=[a-z0-9])(?<!i(?=Phone))(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
NOTE = re.compile(r"\([^)]*\)?")
# only what this release adds to the rules, in the scans' order
KINDS = [
    (
        "phone",
        re.compile(r"(^|_)(cellphone|cell_number|contact_(no|number|num))$|^emergency_contact"),
    ),
    ("pan", re.compile(r"(^|_)pan(_card)?(_no|_number|_num)$")),
    ("aadhaar", re.compile(r"(^|_)(aadhaar|aadhar|adhaar|adhar|uid)(_card)?(_no|_number|_num)?$")),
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
    ("bank_account", re.compile(r"(^|_)(bank_)?acc_(no|number|num)$|(^|_)iban$")),
    ("dob", re.compile(r"(^|_)birthdate$")),
    (
        "salary",
        re.compile(
            r"(^|_)(salary|ctc|wage|wages|basic_pay|gross_pay|net_pay)"
            r"(_amount|_amt)?(_(monthly|annual|yearly|per_month|per_year|per_annum|pm|pa))?$"
        ),
    ),
    ("name", re.compile(r"(^|_)contact_person(_name)?$|^surname$")),
]

table = sa.table(
    "source_table",
    sa.column("id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("personal_count", sa.Integer()),
    sa.column("newest_date", sa.Date()),
)
column = sa.table(
    "source_column",
    sa.column("id", sa.Uuid()),
    sa.column("table_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("is_personal", sa.Boolean()),
    sa.column("personal_kind", sa.String()),
    sa.column("stats", sa.JSON(none_as_null=True)),
)
tab = sa.table(
    "sheet_tab",
    sa.column("id", sa.Uuid()),
    sa.column("table_id", sa.Uuid()),
    sa.column("shape", sa.JSON()),
)


def split(name: str) -> str:
    return CAMEL.sub("_", name.strip()).lower().replace(" ", "_").replace("-", "_")


def kind_of(name: str) -> str | None:
    # a name is read as it stands and with its capitals as word breaks, as a scan does
    for text in (name, NOTE.sub(" ", name).strip()):
        for words in (text.strip().lower().replace(" ", "_").replace("-", "_"), split(text)):
            for kind, pat in KINDS:
                if pat.search(words):
                    return kind
    return None


def _columns(bind: sa.Connection) -> None:
    found: dict[object, dict[str, str]] = {}
    for cid, tid, name in bind.execute(
        sa.select(column.c.id, column.c.table_id, column.c.name).where(
            sa.not_(column.c.is_personal)
        )
    ).all():
        kind = kind_of(name)
        if kind is None:
            continue
        found.setdefault(tid, {})[name] = kind
        bind.execute(
            sa.update(column)
            .where(column.c.id == cid)
            .values(is_personal=True, personal_kind=kind, stats=None)
        )
    for tid, names in found.items():
        n = bind.execute(
            sa.select(sa.func.count())
            .select_from(column)
            .where(column.c.table_id == tid, column.c.is_personal)
        ).scalar()
        bind.execute(sa.update(table).where(table.c.id == tid).values(personal_count=n))
        _shape(bind, tid, set(names))


def _shape(bind: sa.Connection, tid: object, found: set[str]) -> None:
    for tab_id, shape in bind.execute(
        sa.select(tab.c.id, tab.c.shape).where(tab.c.table_id == tid)
    ).all():
        if not isinstance(shape, dict):
            continue
        new = dict(shape)
        cols = [dict(c) for c in shape.get("columns") or []]
        for c in cols:
            if str(c.get("header"))[:200] in found:
                c.update(distinct=0, personal=True)
        new["columns"] = cols
        if "totals" in new:
            new["totals"] = {
                h: v for h, v in (new["totals"] or {}).items() if str(h)[:200] not in found
            }
        new.pop("preview", None)  # its rows hold the cells; the check page reads the tab again
        dates = [c for c in cols if c.get("kind") == "date"]
        if dates and all(c.get("personal") for c in dates):
            new["newest_date"] = new["yearless"] = None
            bind.execute(sa.update(table).where(table.c.id == tid).values(newest_date=None))
        bind.execute(sa.update(tab).where(tab.c.id == tab_id).values(shape=new))


def upgrade() -> None:
    _columns(op.get_bind())


def downgrade() -> None:
    """Nothing: what was cleared can't be, and shouldn't be, put back."""
