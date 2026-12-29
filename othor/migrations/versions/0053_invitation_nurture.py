# SPDX-License-Identifier: Apache-2.0
"""invitation.nurture: a company set up from an `othor admin invite` invitation is founder-led
(no trial emails) unless the invitation was made with `--nurture` (owner, 13 Dec 2026).

Revision ID: 0053_invitation_nurture
Revises: 0052_nurture_block
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0053_invitation_nurture"
down_revision = "0052_nurture_block"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # plain ADD COLUMN, never a table rebuild (as 0051)
    op.add_column(
        "invitation",
        sa.Column("nurture", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    with op.batch_alter_table("invitation", recreate="never") as b:
        b.drop_column("nurture")
