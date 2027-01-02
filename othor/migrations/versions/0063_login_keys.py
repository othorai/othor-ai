# SPDX-License-Identifier: Apache-2.0
"""Login keys under names the earlier rules missed (0.61.21).

api_key, access_token, refresh_token, secret_key, client_secret, private_key and the like weren't
recognised as private. New scans recognise them; this flags the columns earlier scans kept, clears
their statistics, and clears what a Google Sheets tab's shape holds of them (total, count of
different values, newest date, kept rows). From here the compiler refuses them, without waiting
for a scan.

The name rule is frozen here as it stood, so the migration never changes meaning. Data only;
running it again changes nothing. The downgrade has nothing to put back.

Revision ID: 0063_login_keys
Revises: 0062_personal_names
Create Date: 2027-01-02
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0063_login_keys"
down_revision = "0062_personal_names"
branch_labels = None
depends_on = None

CAMEL = re.compile(r"(?<=[a-z0-9])(?<!i(?=Phone))(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
NOTE = re.compile(r"\([^)]*\)?")
# only what this release adds to the rules
KINDS = [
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
