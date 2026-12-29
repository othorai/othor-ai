# SPDX-License-Identifier: Apache-2.0
"""Stripe billing (0.60, othor.billing): company.plan_currency, billing_renews_at,
billing_card_brand, billing_card_last4, billing_failed_at; billing_event (each Stripe webhook
event once, by its id) and billing_invoice (paid invoices for Billing & plans). Read only where
OTHOR_BILLING=stripe. Plain ADD COLUMN and CREATE TABLE (SQLite-safe, as 0055).

Revision ID: 0056_billing_stripe
Revises: 0055_company_plan
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0056_billing_stripe"
down_revision = "0055_company_plan"
branch_labels = None
depends_on = None

COLS = (
    ("plan_currency", sa.String(length=3)),
    ("billing_renews_at", sa.DateTime(timezone=True)),
    ("billing_card_brand", sa.String(length=16)),
    ("billing_card_last4", sa.String(length=4)),
    ("billing_failed_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    for name, kind in COLS:
        op.add_column("company", sa.Column(name, kind, nullable=True))
    op.create_table(
        "billing_event",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("stripe_id", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("object_id", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["company_id"], ["company.id"], name=op.f("fk_billing_event_company_id_company")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_event")),
        sa.UniqueConstraint("stripe_id", name=op.f("uq_billing_event_stripe_id")),
    )
    op.create_index(
        op.f("ix_billing_event_company_id"), "billing_event", ["company_id"], unique=False
    )
    op.create_table(
        "billing_invoice",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("stripe_id", sa.String(length=255), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("plan", sa.String(length=16), nullable=True),
        sa.Column("plan_numbers", sa.Integer(), nullable=True),
        sa.Column("plan_cycle", sa.String(length=8), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("pdf_url", sa.String(length=1000), nullable=True),
        sa.ForeignKeyConstraint(
            ["company_id"], ["company.id"], name=op.f("fk_billing_invoice_company_id_company")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_invoice")),
        sa.UniqueConstraint("stripe_id", name=op.f("uq_billing_invoice_stripe_id")),
    )
    op.create_index(
        op.f("ix_billing_invoice_company_id"), "billing_invoice", ["company_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_billing_invoice_company_id"), table_name="billing_invoice")
    op.drop_table("billing_invoice")
    op.drop_index(op.f("ix_billing_event_company_id"), table_name="billing_event")
    op.drop_table("billing_event")
    with op.batch_alter_table("company", recreate="never") as t:
        for name, _kind in reversed(COLS):
            t.drop_column(name)
