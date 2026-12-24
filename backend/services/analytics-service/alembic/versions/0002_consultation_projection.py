"""Minimal consultation and rating facts for FR-17."""

from alembic import op

revision = "0002_consultation_projection"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analytics.consultation_projection (
            id BIGINT PRIMARY KEY,
            status VARCHAR(16) NOT NULL,
            unit_id BIGINT NOT NULL,
            unit_name VARCHAR(128) NOT NULL,
            topic_id BIGINT NOT NULL,
            topic_name VARCHAR(128) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            closed_at TIMESTAMPTZ,
            first_reply_at TIMESTAMPTZ,
            first_reply_due DATE,
            initial_rating SMALLINT CHECK (initial_rating BETWEEN 1 AND 5),
            initial_at TIMESTAMPTZ,
            follow_up_rating SMALLINT CHECK (follow_up_rating BETWEEN 1 AND 5),
            follow_up_at TIMESTAMPTZ
        )
        """
    )


def downgrade() -> None:
    op.drop_table("consultation_projection", schema="analytics")
