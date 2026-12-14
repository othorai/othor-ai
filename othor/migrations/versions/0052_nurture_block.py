# SPDX-License-Identifier: Apache-2.0
"""nurture_block: the people the founder's trial emails skip (0.57, `othor admin nurture`):
stop, hold until a date, or the do-not-contact list, by lowercased email. Instance-level, like
platform_event; company_id is optional. Plain CREATE TABLE (SQLite-safe).

Revision ID: 0052_nurture_block
Revises: 0051_company_nurture
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0052_nurture_block"
down_revision = "0051_company_nurture"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "nurture_block",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"], ["company.id"], name=op.f("fk_nurture_block_company_id_company")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_nurture_block")),
    )
    op.create_index("ix_nurture_block_email", "nurture_block", ["email"])


def downgrade() -> None:
    op.drop_index("ix_nurture_block_email", table_name="nurture_block")
    op.drop_table("nurture_block")
