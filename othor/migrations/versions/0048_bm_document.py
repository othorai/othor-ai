# SPDX-License-Identifier: Apache-2.0
"""bm_ref, bm_export, bm_import: the Business Model as a document, out and back in (0.42, owner
27 Nov 2026): stable entry numbers, each download, and each uploaded document's change list.
Plain CREATE TABLE only (SQLite-safe); every table carries company_id and workspace_id.

Revision ID: 0048_bm_document
Revises: 0047_company_tab_icon
Create Date: 2026-11-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0048_bm_document"
down_revision = "0047_company_tab_icon"
branch_labels = None
depends_on = None


def _tenant() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
    ]


def _keys(name: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["company_id"], ["company.id"], name=op.f(f"fk_{name}_company_id_company")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    ]


def upgrade() -> None:
    op.create_table(
        "bm_ref",
        *_tenant(),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("ref", sa.String(length=8), nullable=False),
        *_keys("bm_ref"),
        sa.UniqueConstraint("company_id", "ref", name=op.f("uq_bm_ref_company_id_ref")),
        sa.UniqueConstraint(
            "company_id", "type", "key", name=op.f("uq_bm_ref_company_id_type_key")
        ),
    )
    op.create_index(op.f("ix_bm_ref_company_id"), "bm_ref", ["company_id"], unique=False)
    op.create_table(
        "bm_export",
        *_tenant(),
        sa.Column("doc_id", sa.String(length=16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("entries", sa.JSON(), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        *_keys("bm_export"),
    )
    op.create_index(op.f("ix_bm_export_company_id"), "bm_export", ["company_id"], unique=False)
    op.create_index("ix_bm_export_doc", "bm_export", ["company_id", "doc_id"], unique=False)
    op.create_table(
        "bm_import",
        *_tenant(),
        sa.Column("file_name", sa.String(length=300), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("file_kind", sa.String(length=8), nullable=False),
        sa.Column("storage_path", sa.String(length=200), nullable=True),
        sa.Column("export_id", sa.Uuid(), nullable=True),
        sa.Column("doc_id", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("version_at", sa.Integer(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("version_applied", sa.Integer(), nullable=True),
        sa.Column("applied", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_keys("bm_import"),
    )
    op.create_index(op.f("ix_bm_import_company_id"), "bm_import", ["company_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_bm_import_company_id"), table_name="bm_import")
    op.drop_table("bm_import")
    op.drop_index("ix_bm_export_doc", table_name="bm_export")
    op.drop_index(op.f("ix_bm_export_company_id"), table_name="bm_export")
    op.drop_table("bm_export")
    op.drop_index(op.f("ix_bm_ref_company_id"), table_name="bm_ref")
    op.drop_table("bm_ref")
