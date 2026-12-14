# SPDX-License-Identifier: Apache-2.0
"""company.origin and company.sample_ends_at: a company copied from a sample company for a
visitor to explore (othor.ai's website plug-in, 13 Dec 2026; docs/plans/sample-signup.md). The
founder's emails pick the sample track for it (othor.nurture), and it closes at
`sample_ends_at`. Plain ADD COLUMN, never a table rebuild (as 0051).

Revision ID: 0054_company_sample
Revises: 0053_invitation_nurture
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0054_company_sample"
down_revision = "0053_invitation_nurture"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("company", sa.Column("origin", sa.String(length=16), nullable=True))
    op.add_column("company", sa.Column("sample_ends_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("company", recreate="never") as t:
        t.drop_column("sample_ends_at")
        t.drop_column("origin")
