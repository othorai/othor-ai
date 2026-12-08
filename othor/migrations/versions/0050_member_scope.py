# SPDX-License-Identifier: Apache-2.0
"""Members 2.0 (0.49): membership.scope and .title (a member's part of the business, in the
brief-scope shape), and snooze.user_id / mute.user_id (a member's own snooze or mute hides a
finding for them only; the night reads only the company's, user_id NULL). Plain ADD COLUMN
(SQLite-safe, no table rebuild); every existing row keeps its meaning (NULL: an admin's
everything, a company-wide hold).

Revision ID: 0050_member_scope
Revises: 0049_chat_history
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0050_member_scope"
down_revision = "0049_chat_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("membership", sa.Column("scope", sa.JSON(), nullable=True))
    op.add_column("membership", sa.Column("title", sa.String(length=120), nullable=True))
    op.add_column("snooze", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.add_column("mute", sa.Column("user_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("mute") as b:
        b.drop_column("user_id")
    with op.batch_alter_table("snooze") as b:
        b.drop_column("user_id")
    with op.batch_alter_table("membership") as b:
        b.drop_column("title")
        b.drop_column("scope")
