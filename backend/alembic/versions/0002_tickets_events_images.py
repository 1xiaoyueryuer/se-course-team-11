"""create tickets, events and images

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tickets",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "public_no",
            sa.String(length=16),
            sa.Computed("'BZ-' || lpad(id::text, 8, '0')", persisted=True),
            nullable=False,
        ),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("unit_id", sa.BigInteger(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("contact_phone", sa.String(length=20), nullable=False),
        sa.Column("is_public", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'submitted'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('submitted', 'processing', 'replied', 'closed')",
            name="ck_tickets_status",
        ),
        sa.CheckConstraint("char_length(content) BETWEEN 10 AND 2000", name="ck_tickets_content_length"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], name="fk_tickets_student_id_users"),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"], name="fk_tickets_unit_id_units"),
        sa.PrimaryKeyConstraint("id", name="pk_tickets"),
        sa.UniqueConstraint("public_no", name="uq_tickets_public_no"),
    )

    op.create_table(
        "ticket_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("status_after", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_unit_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('submit', 'accept', 'reply', 'close')",
            name="ck_ticket_events_event_type",
        ),
        sa.CheckConstraint(
            "status_after IN ('submitted', 'processing', 'replied', 'closed')",
            name="ck_ticket_events_status_after",
        ),
        sa.CheckConstraint("event_type <> 'reply' OR content IS NOT NULL", name="ck_ticket_events_reply_content"),
        sa.CheckConstraint(
            "content IS NULL OR char_length(content) <= 2000",
            name="ck_ticket_events_content_length",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["tickets.id"],
            name="fk_ticket_events_ticket_id_tickets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_ticket_events_actor_user_id_users"),
        sa.ForeignKeyConstraint(["actor_unit_id"], ["units.id"], name="fk_ticket_events_actor_unit_id_units"),
        sa.PrimaryKeyConstraint("id", name="pk_ticket_events"),
    )

    op.create_table(
        "ticket_images",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("storage_path", sa.String(length=255), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("mime", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')",
            name="ck_ticket_images_mime",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["tickets.id"],
            name="fk_ticket_images_ticket_id_tickets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ticket_images"),
        sa.UniqueConstraint("storage_path", name="uq_ticket_images_storage_path"),
    )

    op.execute(
        "CREATE INDEX ix_tickets_unit_status_created ON tickets (unit_id, status, created_at DESC)"
    )
    op.execute("CREATE INDEX ix_tickets_student_created ON tickets (student_id, created_at DESC)")
    op.execute("CREATE INDEX ix_tickets_status_created ON tickets (status, created_at DESC)")
    op.execute(
        "CREATE INDEX ix_ticket_events_ticket_created "
        "ON ticket_events (ticket_id, created_at ASC, id ASC)"
    )


def downgrade() -> None:
    op.drop_table("ticket_images")
    op.drop_table("ticket_events")
    op.drop_table("tickets")
