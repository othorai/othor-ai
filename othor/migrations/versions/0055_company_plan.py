# SPDX-License-Identifier: Apache-2.0
"""company.plan, plan_numbers, plan_cycle, plan_until, billing_customer_id,
billing_subscription_id: the hosted plans (othor.plans, 16 Dec 2026; docs/plans/app-plans-billing.md).
Read only where OTHOR_BILLING is on; a self-hosted install ignores them. Existing companies get
their plan from `othor admin plans start` (a command, so a self-hosted copy is never touched).
Plain ADD COLUMN, never a table rebuild (as 0054).

Revision ID: 0055_company_plan
Revises: 0054_company_sample
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0055_company_plan"
down_revision = "0054_company_sample"
branch_labels = None
depends_on = None

COLS = (
    ("plan", sa.String(length=16)),
    ("plan_numbers", sa.Integer()),
    ("plan_cycle", sa.String(length=8)),
    ("plan_until", sa.DateTime(timezone=True)),
    ("billing_customer_id", sa.String(length=64)),
    ("billing_subscription_id", sa.String(length=64)),
)


def upgrade() -> None:
    for name, kind in COLS:
        op.add_column("company", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("company", recreate="never") as t:
        for name, _kind in reversed(COLS):
            t.drop_column(name)
