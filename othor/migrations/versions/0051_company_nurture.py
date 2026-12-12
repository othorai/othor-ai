# SPDX-License-Identifier: Apache-2.0
"""company.nurture_stopped_at and company.founder_led: the founder's emails to a free trial
(0.57). The footer's stop link sets the first; `othor admin trial <slug> --founder-led` sets the
second (a founder-led trial gets none). Plain ADD COLUMN, never a
table rebuild (as 0044 and 0047: a rebuild of `company` on SQLite breaks the foreign keys that
point at it).

Revision ID: 0051_company_nurture
Revises: 0050_member_scope
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0051_company_nurture"
down_revision = "0050_member_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "company", sa.Column("nurture_stopped_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "company",
        sa.Column("founder_led", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    with op.batch_alter_table("company", recreate="never") as t:
        t.drop_column("founder_led")
        t.drop_column("nurture_stopped_at")
