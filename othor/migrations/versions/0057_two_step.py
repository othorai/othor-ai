# SPDX-License-Identifier: Apache-2.0
"""Two-step sign-in (0.61, othor.core.two_step; docs/plans/two-factor.md, where it was 0056 before
billing took that number): app_user.totp_secret_enc, totp_on_at, totp_last_step,
two_step_attempts, two_step_locked_until; recovery_code (ten per person, HMAC only, each used
once); company.require_two_step. Plain ADD COLUMN and CREATE TABLE (SQLite-safe, as 0056).

Revision ID: 0057_two_step
Revises: 0056_billing_stripe
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "0057_two_step"
down_revision = "0056_billing_stripe"
branch_labels = None
depends_on = None

USER_COLS = (
    ("totp_secret_enc", sa.Text(), True, None),
    ("totp_on_at", sa.DateTime(timezone=True), True, None),
    ("totp_last_step", sa.BigInteger(), True, None),
    ("two_step_attempts", sa.Integer(), False, sa.text("0")),
    ("two_step_locked_until", sa.DateTime(timezone=True), True, None),
)


def upgrade() -> None:
    for name, kind, nullable, default in USER_COLS:
        op.add_column("app_user", sa.Column(name, kind, nullable=nullable, server_default=default))
    op.add_column(
        "company",
        sa.Column("require_two_step", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "recovery_code",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_recovery_code_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recovery_code")),
    )
    op.create_index(op.f("ix_recovery_code_user_id"), "recovery_code", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_recovery_code_user_id"), table_name="recovery_code")
    op.drop_table("recovery_code")
    with op.batch_alter_table("company", recreate="never") as b:
        b.drop_column("require_two_step")
    with op.batch_alter_table("app_user", recreate="never") as b:
        for name, *_ in reversed(USER_COLS):
            b.drop_column(name)
