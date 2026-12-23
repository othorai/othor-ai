# SPDX-License-Identifier: Apache-2.0
"""Per-user billing (owner, 23 Dec 2026; docs/plans/app-plans-billing.md "Seats on Stripe"):
company.billing_seats, the quantity of the company's Stripe subscription as Stripe last reported
it (the users paid for). Read only where OTHOR_BILLING=stripe. Plain ADD COLUMN (SQLite-safe, as
0056).

Revision ID: 0058_billing_seats
Revises: 0057_two_step
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0058_billing_seats"
down_revision = "0057_two_step"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("company", sa.Column("billing_seats", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("company", recreate="never") as b:
        b.drop_column("billing_seats")
