"""create knowledge_qa, events and images

Revision ID: 0001
Revises:
Create Date: 2026-12-22

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_qa",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("consultation_id", sa.String(length=32), nullable=False),
        sa.Column("unit_name", sa.String(length=100), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("image_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('submitted', 'replied', 'closed')", name="ck_knowledge_qa_status"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_qa"),
        sa.UniqueConstraint("consultation_id", name="uq_knowledge_qa_consultation_id"),
    )

    op.create_table(
        "knowledge_qa_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("qa_id", sa.BigInteger(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("status_code", sa.String(length=16), nullable=False),
        sa.Column("status_text", sa.String(length=32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unit_label", sa.String(length=32), nullable=False),
        sa.Column("unit_name", sa.String(length=100), nullable=False),
        sa.Column("content_label", sa.String(length=32), server_default=sa.text("''"), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "status_code IN ('submitted', 'replied', 'closed', 'followup')",
            name="ck_knowledge_qa_events_status_code",
        ),
        sa.ForeignKeyConstraint(
            ["qa_id"],
            ["knowledge_qa.id"],
            name="fk_knowledge_qa_events_qa_id_knowledge_qa",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_qa_events"),
        sa.UniqueConstraint("qa_id", "seq", name="uq_knowledge_qa_events_seq"),
    )

    op.create_table(
        "knowledge_qa_images",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("qa_id", sa.BigInteger(), nullable=False),
        sa.Column("event_id", sa.BigInteger(), nullable=False),
        sa.Column("storage_path", sa.String(length=255), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("mime", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')",
            name="ck_knowledge_qa_images_mime",
        ),
        sa.ForeignKeyConstraint(
            ["qa_id"],
            ["knowledge_qa.id"],
            name="fk_knowledge_qa_images_qa_id_knowledge_qa",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["knowledge_qa_events.id"],
            name="fk_knowledge_qa_images_event_id_knowledge_qa_events",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_qa_images"),
        sa.UniqueConstraint("storage_path", name="uq_knowledge_qa_images_storage_path"),
    )

    op.execute(
        "CREATE INDEX ix_knowledge_qa_unit_asked ON knowledge_qa (unit_name, asked_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_knowledge_qa_status_asked ON knowledge_qa (status, asked_at DESC)"
    )
    op.execute("CREATE INDEX ix_knowledge_qa_asked ON knowledge_qa (asked_at DESC, id DESC)")
    op.execute("CREATE INDEX ix_knowledge_qa_events_qa_seq ON knowledge_qa_events (qa_id, seq)")
    op.execute("CREATE INDEX ix_knowledge_qa_images_qa ON knowledge_qa_images (qa_id)")


def downgrade() -> None:
    op.drop_table("knowledge_qa_images")
    op.drop_table("knowledge_qa_events")
    op.drop_table("knowledge_qa")
