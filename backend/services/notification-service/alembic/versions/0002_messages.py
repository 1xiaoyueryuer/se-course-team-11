"""F05: in-app messages, worker dispatch/scan records and outbox dedupe.

revision: 0002_messages
down_revision: 0001_idempotency_records

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0002_messages"
down_revision = "0001_idempotency_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE notification.messages (
            id BIGSERIAL PRIMARY KEY,
            recipient_user_id BIGINT NOT NULL,
            recipient_role VARCHAR(16) NOT NULL,
            message_type VARCHAR(32) NOT NULL,
            consultation_id BIGINT,
            supervision_id BIGINT,
            title VARCHAR(200) NOT NULL,
            body TEXT NOT NULL,
            dedup_key VARCHAR(200) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            read_at TIMESTAMPTZ,
            CONSTRAINT ck_messages_type
                CHECK (message_type IN ('consultation_closed', 'supervision_timeout')),
            CONSTRAINT uq_messages_dedup_key UNIQUE (dedup_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_messages_recipient_created ON notification.messages "
        "(recipient_user_id, created_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_messages_recipient_unread ON notification.messages "
        "(recipient_user_id, read_at)"
    )

    op.execute(
        """
        CREATE TABLE notification.dispatch_tasks (
            id BIGSERIAL PRIMARY KEY,
            task_type VARCHAR(32) NOT NULL DEFAULT 'supervision_timeout',
            dedup_key VARCHAR(200) NOT NULL,
            consultation_id BIGINT,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_attempt_at TIMESTAMPTZ,
            completed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_dispatch_tasks_status
                CHECK (status IN ('pending', 'done', 'failed')),
            CONSTRAINT ck_dispatch_tasks_attempts CHECK (attempts >= 0),
            CONSTRAINT uq_dispatch_tasks_dedup_key UNIQUE (dedup_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_dispatch_tasks_due ON notification.dispatch_tasks "
        "(status, next_attempt_at, id)"
    )

    op.execute(
        """
        CREATE TABLE notification.deadline_scans (
            id BIGSERIAL PRIMARY KEY,
            scanned_at TIMESTAMPTZ NOT NULL,
            rule_version INTEGER,
            status VARCHAR(16) NOT NULL,
            due_count INTEGER NOT NULL DEFAULT 0,
            new_task_count INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            finished_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_deadline_scans_status
                CHECK (status IN ('completed', 'failed'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_deadline_scans_scanned ON notification.deadline_scans "
        "(scanned_at DESC, id DESC)"
    )

    op.execute(
        """
        CREATE TABLE notification.processed_events (
            event_id BIGINT PRIMARY KEY,
            event_type VARCHAR(64) NOT NULL,
            processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    for table in ("processed_events", "deadline_scans", "dispatch_tasks", "messages"):
        op.execute(f"DROP TABLE IF EXISTS notification.{table} CASCADE")
