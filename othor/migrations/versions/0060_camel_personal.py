# SPDX-License-Identifier: Apache-2.0
"""Personal columns written in camelCase, and whose Google sign-in a source holds (0.61.9).

1. Until now a name such as customerEmail or phoneNumber wasn't recognised as personal, because
   only underscore-separated words were read. New scans recognise it; this flags the columns
   earlier scans kept, clears their statistics, and clears what a Google Sheets tab's shape holds
   of them (total, count of different values, newest date, kept rows). From here the compiler
   refuses them and the next nightly read of a tab leaves them out, without waiting for a scan.
2. `source.connected_by` named the first person to connect a Google source even after someone else
   signed in again for it. It now names the person of the last sign-in, as recorded in the events.

The name rules are frozen here as they stood, so the migration never changes meaning. Data only;
running it again changes nothing. The downgrade has nothing to put back.

Revision ID: 0060_camel_personal
Revises: 0059_sheet_personal
Create Date: 2026-12-25
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0060_camel_personal"
down_revision = "0059_sheet_personal"
branch_labels = None
depends_on = None

CAMEL = re.compile(r"(?<=[a-z0-9])(?<!i(?=Phone))(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
NOTE = re.compile(r"\([^)]*\)?")
KINDS = [
    ("email", re.compile(r"(^|_)e?_?mail(_id|_address)?($|_)|(^|_)email")),
    ("phone", re.compile(r"(^|_)(phone|mobile|mob|telephone|tel|whatsapp)(_no|_number)?($|_)")),
    ("pan", re.compile(r"(^|_)pan(_no|_number|_card)?$")),
    ("aadhaar", re.compile(r"(^|_)(aadhaar|aadhar|uid)(_no|_number)?$")),
    ("bank_account", re.compile(r"(^|_)(bank_)?(account|acct|ac)_(no|number|num)$|^bank_account")),
    ("ifsc", re.compile(r"(^|_)ifsc(_code)?$")),
    ("ssn", re.compile(r"(^|_)(ssn|social_security|itin)(_no|_number|_last_?4)?$")),
    ("address", re.compile(r"(^|_)(address|addr|street)(_line)?(_?\d)?$|^(home|residential)_")),
    ("dob", re.compile(r"(^|_)(dob|date_of_birth|birth_date|birthday)$")),
    (
        "salary",
        re.compile(r"(^|_)(salary|ctc|wage|wages|basic_pay|gross_pay)(_amount|_amt)?$"),
    ),
    (
        "name",
        re.compile(
            r"^(full|first|last|middle|given|family|person|contact|employee|emp|staff|"
            r"father|mother|spouse|nominee)_?name$|(^|_)(contact|buyer|rep)_name$"
        ),
    ),
]
BARE_NAME = re.compile(r"^(name|names)$")
BARE_CONTACT = re.compile(r"^(phone|mobile|email|e_mail|email_id|phone_no|mobile_no)$")
PEOPLE = re.compile(
    r"(^|_)(employee|employees|emp|staff|contact|contacts|person|persons|people|"
    r"user|users|member|members|payroll|hr)($|_)"
)

source = sa.table(
    "source",
    sa.column("id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("connected_by", sa.String()),
)
event = sa.table(
    "event",
    sa.column("actor", sa.String()),
    sa.column("action", sa.String()),
    sa.column("object_id", sa.String()),
    sa.column("at", sa.DateTime()),
)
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


def kind_of(name: str, people: bool) -> str | None:
    for text in (name, NOTE.sub(" ", name)):
        words = split(text)
        if BARE_NAME.match(words):
            return "name" if people else None
        for kind, pat in KINDS:
            if pat.search(words):
                return kind
    return None


def _columns(bind: sa.Connection) -> None:
    by_table: dict[object, list[tuple[object, str, bool]]] = {}
    for cid, tid, name, personal in bind.execute(
        sa.select(column.c.id, column.c.table_id, column.c.name, column.c.is_personal)
    ):
        by_table.setdefault(tid, []).append((cid, name, bool(personal)))
    names = {i: n for i, n in bind.execute(sa.select(table.c.id, table.c.name))}
    for tid, cols in by_table.items():
        people = bool(PEOPLE.search(split(str(names.get(tid, ""))))) or any(
            BARE_CONTACT.match(split(n)) for _i, n, _p in cols if CAMEL.search(n.strip())
        )
        found: dict[str, str] = {}
        for cid, name, personal in cols:
            # only what the split adds: a capital inside this name, or in its table's
            camel = CAMEL.search(name.strip()) or CAMEL.search(str(names.get(tid, "")).strip())
            bare_beside = people and BARE_NAME.match(split(name))
            kind = kind_of(name, people) if camel or bare_beside else None
            if personal or kind is None:
                continue
            found[name] = kind
            bind.execute(
                sa.update(column)
                .where(column.c.id == cid)
                .values(is_personal=True, personal_kind=kind, stats=None)
            )
        if not found:
            continue
        bind.execute(
            sa.update(table)
            .where(table.c.id == tid)
            .values(personal_count=sum(1 for _i, _n, p in cols if p) + len(found))
        )
        _shape(bind, tid, set(found))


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


def _signed_in_by(bind: sa.Connection) -> None:
    for sid, by in bind.execute(
        sa.select(source.c.id, source.c.connected_by).where(source.c.kind == "gsheets")
    ).all():
        last = bind.execute(
            sa.select(event.c.actor)
            .where(event.c.action == "source.reconnected", event.c.object_id == str(sid))
            .order_by(event.c.at.desc())
            .limit(1)
        ).scalar()
        if last and last != by:
            bind.execute(sa.update(source).where(source.c.id == sid).values(connected_by=last))


def upgrade() -> None:
    bind = op.get_bind()
    _columns(bind)
    _signed_in_by(bind)


def downgrade() -> None:
    """Nothing: what was cleared can't be, and shouldn't be, put back."""
