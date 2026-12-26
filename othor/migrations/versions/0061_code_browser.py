# SPDX-License-Identifier: Apache-2.0
"""Which browser asked for a sign-in code (0.61.13): login_code.browser and .network (HMACs only)
and .known. Plain ADD COLUMN (SQLite-safe, as 0057). Codes live ten minutes: nothing to fill in.

Revision ID: 0061_code_browser
Revises: 0060_camel_personal
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0061_code_browser"
down_revision = "0060_camel_personal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("login_code", sa.Column("browser", sa.String(64), nullable=True))
    op.add_column("login_code", sa.Column("network", sa.String(64), nullable=True))
    op.add_column(
        "login_code", sa.Column("known", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    with op.batch_alter_table("login_code") as b:
        b.drop_column("known")
        b.drop_column("network")
        b.drop_column("browser")
