"""F05: stage timeout supervision records and notification outbox cursor.

revision: 0003_f05_supervisions
down_revision: 0002_consultation

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0003_f05_supervisions"
down_revision = "0002_consultation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.consultations "
        "ADD COLUMN stage_no INTEGER NOT NULL DEFAULT 0"
    )
    op.execute(
        "ALTER TABLE consultation.consultations ADD COLUMN stage_rule_version INTEGER"
    )
    # Existing claimed consultations used the initial default rule version (3 workdays).
    op.execute(
        "UPDATE consultation.consultations SET stage_no = 1, stage_rule_version = 1 "
        "WHERE stage_started_at IS NOT NULL"
    )

    op.execute(
        """
        CREATE TABLE consultation.supervisions (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            trigger_type VARCHAR(16) NOT NULL DEFAULT 'timeout',
            rule_version INTEGER NOT NULL,
            stage_no INTEGER NOT NULL,
            due_at DATE NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'open',
            dedup_key VARCHAR(128) NOT NULL,
            resolved_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_supervisions_trigger_type
                CHECK (trigger_type IN ('timeout')),
            CONSTRAINT ck_supervisions_status CHECK (status IN ('open', 'resolved')),
            CONSTRAINT uq_supervisions_dedup_key UNIQUE (dedup_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_supervisions_consultation ON consultation.supervisions "
        "(consultation_id, id)"
    )
    op.execute(
        "CREATE INDEX ix_supervisions_open ON consultation.supervisions "
        "(status, consultation_id)"
    )

    op.execute(
        "ALTER TABLE consultation.outbox_events "
        "ADD COLUMN notification_consumed_at TIMESTAMPTZ"
    )
    op.execute(
        "CREATE INDEX ix_outbox_events_notification_pending "
        "ON consultation.outbox_events (notification_consumed_at, id)"
    )


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS consultation.ix_outbox_events_notification_pending"
    )
    op.execute(
        "ALTER TABLE consultation.outbox_events DROP COLUMN IF EXISTS notification_consumed_at"
    )
    op.execute("DROP TABLE IF EXISTS consultation.supervisions CASCADE")
    op.execute(
        "ALTER TABLE consultation.consultations DROP COLUMN IF EXISTS stage_rule_version"
    )
    op.execute("ALTER TABLE consultation.consultations DROP COLUMN IF EXISTS stage_no")
