"""FR-21: sensitive information detection findings.

revision: 0004_sensitive_findings
down_revision: 0003_f05_supervisions

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0004_sensitive_findings"
down_revision = "0003_f05_supervisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE consultation.sensitive_findings (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            source_type VARCHAR(24) NOT NULL,
            source_id BIGINT,
            source_version INTEGER NOT NULL,
            matches JSONB NOT NULL DEFAULT '[]'::jsonb,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            resolution_action VARCHAR(16),
            resolved_by BIGINT,
            resolved_at TIMESTAMPTZ,
            resolution_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_sensitive_findings_source_type CHECK (
                source_type IN ('public_content', 'timeline_event', 'final_reply')
            ),
            CONSTRAINT ck_sensitive_findings_status CHECK (
                status IN ('pending', 'resolved', 'ignored', 'superseded')
            ),
            CONSTRAINT ck_sensitive_findings_action CHECK (
                resolution_action IN ('redact', 'restrict', 'ignore')
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_sensitive_findings_status ON consultation.sensitive_findings "
        "(status, id)"
    )
    op.execute(
        "CREATE INDEX ix_sensitive_findings_consultation ON consultation.sensitive_findings "
        "(consultation_id, source_type, source_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS consultation.ix_sensitive_findings_consultation")
    op.execute("DROP INDEX IF EXISTS consultation.ix_sensitive_findings_status")
    op.execute("DROP TABLE IF EXISTS consultation.sensitive_findings CASCADE")
