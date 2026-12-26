"""Supervision facts projected by creation time for FR-17."""

from alembic import op

revision = "0003_supervision_projection"
down_revision = "0002_consultation_projection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analytics.supervision_projection (
            id BIGINT PRIMARY KEY,
            consultation_id BIGINT NOT NULL,
            unit_id BIGINT NOT NULL,
            unit_name VARCHAR(128) NOT NULL,
            topic_id BIGINT NOT NULL,
            topic_name VARCHAR(128) NOT NULL,
            trigger_type VARCHAR(16) NOT NULL
                CHECK (trigger_type IN ('timeout')),
            rule_version INTEGER NOT NULL,
            stage_no INTEGER NOT NULL,
            due_at DATE NOT NULL,
            status VARCHAR(16) NOT NULL
                CHECK (status IN ('open', 'resolved')),
            created_at TIMESTAMPTZ NOT NULL,
            resolved_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_supervision_projection_created_at
            ON analytics.supervision_projection (created_at, consultation_id)
        """
    )


def downgrade() -> None:
    op.drop_table("supervision_projection", schema="analytics")
