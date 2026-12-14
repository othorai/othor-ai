# SPDX-License-Identifier: Apache-2.0
"""chat_thread.user_id, title, deleted_at: Ask Othor AI's conversations, many per person (Chat 2.0,
0.43, M43.10). Plain ADD COLUMN and one index (SQLite-safe, no table rebuild). The company's
existing shared "ask" thread goes to its super admin (the only person who could ask before
members), titled by code from its first question; the Questions and Business Model threads stay
one per company, with no user.

Revision ID: 0049_chat_history
Revises: 0048_bm_document
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0049_chat_history"
down_revision = "0048_bm_document"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_thread", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.add_column("chat_thread", sa.Column("title", sa.String(length=200), nullable=True))
    op.add_column("chat_thread", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_chat_thread_user", "chat_thread", ["company_id", "user_id"], unique=False)
    _claim_shared_ask_threads()


def _claim_shared_ask_threads() -> None:
    """Each company's one shared Ask thread becomes its super admin's first conversation."""
    bind = op.get_bind()
    thread = sa.table(
        "chat_thread",
        sa.column("id", sa.Uuid()),
        sa.column("company_id", sa.Uuid()),
        sa.column("purpose", sa.String()),
        sa.column("subject", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("title", sa.String()),
    )
    message = sa.table(
        "chat_message",
        sa.column("thread_id", sa.Uuid()),
        sa.column("role", sa.String()),
        sa.column("text", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    member = sa.table(
        "membership",
        sa.column("company_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("role", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(
        sa.select(thread.c.id, thread.c.company_id).where(
            thread.c.purpose == "othor", thread.c.subject == "ask", thread.c.user_id.is_(None)
        )
    ).all()
    for tid, cid in rows:
        owner = bind.execute(
            sa.select(member.c.user_id)
            .where(member.c.company_id == cid, member.c.role == "owner")
            .order_by(member.c.created_at)
            .limit(1)
        ).scalar()
        first = bind.execute(
            sa.select(message.c.text)
            .where(message.c.thread_id == tid, message.c.role == "user")
            .order_by(message.c.created_at)
            .limit(1)
        ).scalar()
        if owner is None or first is None:
            continue  # nobody asked anything: left as it was, shown to no one
        bind.execute(
            sa.update(thread)
            .where(thread.c.id == tid)
            .values(user_id=owner, title=title_from(str(first)))
        )


def title_from(text: str) -> str:
    """A frozen copy of `othor.chat.history.title_from` (0.43): the first line, shortened at a
    word to 80 characters."""
    import textwrap

    line = next((x.strip() for x in text.splitlines() if x.strip()), "")
    return textwrap.shorten(line, width=80, placeholder="…") or "Conversation"


def downgrade() -> None:
    op.drop_index("ix_chat_thread_user", table_name="chat_thread")
    with op.batch_alter_table("chat_thread", recreate="never") as t:
        t.drop_column("deleted_at")
        t.drop_column("title")
        t.drop_column("user_id")
