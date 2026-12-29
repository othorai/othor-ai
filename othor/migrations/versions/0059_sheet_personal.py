# SPDX-License-Identifier: Apache-2.0
"""Personal values out of sheet_tab.shape (24 Dec 2026). Until now a Google Sheets scan kept, for
a tab awaiting its check (10c), a few of its rows whole, and for every tab each number column's
total and each column's count of different values, personal columns included. New scans don't
(connectors/sheets/personal.py); this clears what earlier ones left:

- a personal column (flagged by the scan, or named as one below) loses its total, its count and
  its cells in the kept rows; its header stays, so the check page reads as a new scan's would;
- when a personal name stands in a kept row that isn't the header row, the header was read wrong
  and the columns can't be told apart: the rows and totals go, and the check page is empty until
  the tab is read again (its header stepper does that);
- a newest date that only a personal date column can have given goes, there and on source_table.

The name rules are frozen here as they stood, so the migration never changes meaning. Data only,
one tab at a time; running it again changes nothing. The downgrade has nothing to put back.

Revision ID: 0059_sheet_personal
Revises: 0058_billing_seats
Create Date: 2026-12-24
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0059_sheet_personal"
down_revision = "0058_billing_seats"
branch_labels = None
depends_on = None

NAMES = re.compile(
    r"(^|_)e?_?mail(_id|_address)?($|_)|(^|_)email"
    r"|(^|_)(phone|mobile|mob|telephone|tel|whatsapp)(_no|_number)?($|_)"
    r"|(^|_)pan(_no|_number|_card)?$"
    r"|(^|_)(aadhaar|aadhar|uid)(_no|_number)?$"
    r"|(^|_)(bank_)?(account|acct|ac)_(no|number|num)$|^bank_account"
    r"|(^|_)ifsc(_code)?$"
    r"|(^|_)(ssn|social_security|itin)(_no|_number|_last_?4)?$"
    r"|(^|_)(address|addr|street)(_line)?(_?\d)?$|^(home|residential)_"
    r"|(^|_)(dob|date_of_birth|birth_date|birthday)$"
    r"|(^|_)(salary|ctc|wage|wages|basic_pay|gross_pay)$"
    r"|^(full|first|last|middle|given|family|person|contact|employee|emp|staff|"
    r"father|mother|spouse|nominee)_?name$|(^|_)(contact|buyer|rep)_name$"
)
NOTE = re.compile(r"\([^)]*\)?")
TOTAL = re.compile(r"^\s*(grand\s+)?(sub\s*)?total\b", re.I)

tab = sa.table(
    "sheet_tab",
    sa.column("id", sa.Uuid()),
    sa.column("table_id", sa.Uuid()),
    sa.column("shape", sa.JSON()),
)
table = sa.table("source_table", sa.column("id", sa.Uuid()), sa.column("newest_date", sa.Date()))
column = sa.table(
    "source_column",
    sa.column("table_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("is_personal", sa.Boolean()),
)


def named(text: object) -> bool:
    words = NOTE.sub(" ", str(text)).strip().lower()
    return bool(words) and bool(NAMES.search(words.replace(" ", "_").replace("-", "_")))


def cleaned(shape: dict, flagged: set[str]) -> tuple[dict, bool]:
    """The shape without its personal values, and whether its newest date was one."""
    out = dict(shape)
    cols = [dict(c) for c in shape.get("columns") or []]
    personal = {
        i
        for i, c in enumerate(cols)
        if c.get("header") and (str(c["header"])[:200] in flagged or named(c["header"]))
    }
    for i in personal:
        cols[i].update(distinct=0, personal=True)
    if cols:
        out["columns"] = cols
    headers = {cols[i]["header"] for i in personal}
    if "totals" in out:
        out["totals"] = {h: v for h, v in (out["totals"] or {}).items() if h not in headers}
    header = shape.get("header_row")
    preview = shape.get("preview")
    if preview:
        rows = preview.get("rows") or []
        if any(n != header and any(named(v) for v in cells) for n, cells in rows):
            del out["preview"]
            out.pop("totals", None)
        else:
            out["preview"] = {**preview, "rows": [[n, list(cells)] for n, cells in rows]}
            for n, cells in out["preview"]["rows"]:
                if header and n > header:
                    for i in personal:
                        if i < len(cells):
                            m = TOTAL.match(str(cells[i]))
                            cells[i] = m.group(0).strip() if m else ""
    dates = {i for i, c in enumerate(cols) if c.get("kind") == "date"}
    born = bool(dates) and dates <= personal
    if born:
        out["newest_date"] = None
        out["yearless"] = None
    return out, born


def upgrade() -> None:
    bind = op.get_bind()
    flagged: dict[object, set[str]] = {}
    for table_id, name in bind.execute(
        sa.select(column.c.table_id, column.c.name)
        .join(tab, tab.c.table_id == column.c.table_id)
        .where(column.c.is_personal.is_(True))
    ):
        flagged.setdefault(table_id, set()).add(name)
    for tab_id in bind.execute(sa.select(tab.c.id)).scalars().all():
        table_id, shape = bind.execute(
            sa.select(tab.c.table_id, tab.c.shape).where(tab.c.id == tab_id)
        ).one()
        if not isinstance(shape, dict):
            continue
        new, born = cleaned(shape, flagged.get(table_id, set()))
        if new != shape:
            bind.execute(sa.update(tab).where(tab.c.id == tab_id).values(shape=new))
        if born and table_id is not None:
            bind.execute(sa.update(table).where(table.c.id == table_id).values(newest_date=None))


def downgrade() -> None:
    """Nothing: what was removed can't be, and shouldn't be, put back."""
