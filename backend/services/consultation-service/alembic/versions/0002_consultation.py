"""Consultation service tables: consultations, attachments, timeline events, contacts,
evaluations, rectifications, FAQ nominations, privacy requests and the outbox.

revision: 0002_consultation
down_revision: 0001_idempotency_records

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0002_consultation"
down_revision = "0001_idempotency_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE consultation.consultations (
            id BIGSERIAL PRIMARY KEY,
            type VARCHAR(16) NOT NULL,
            topic_id BIGINT NOT NULL,
            topic_name VARCHAR(128) NOT NULL,
            unit_id BIGINT NOT NULL,
            unit_name VARCHAR(128) NOT NULL,
            student_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            public_content TEXT NOT NULL,
            visibility VARCHAR(16) NOT NULL DEFAULT 'restricted',
            identity_visible_to_unit BOOLEAN NOT NULL DEFAULT TRUE,
            phone_included BOOLEAN NOT NULL DEFAULT FALSE,
            phone_snapshot VARCHAR(32),
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            claimed_by BIGINT,
            claimed_at TIMESTAMPTZ,
            final_reply TEXT,
            first_reply_at TIMESTAMPTZ,
            stage_started_at TIMESTAMPTZ,
            stage_due_at DATE,
            closed_at TIMESTAMPTZ,
            cancelled_at TIMESTAMPTZ,
            redacted_at TIMESTAMPTZ,
            row_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_consultations_type
                CHECK (type IN ('consultation', 'suggestion', 'complaint', 'repair')),
            CONSTRAINT ck_consultations_visibility CHECK (visibility IN ('public', 'restricted')),
            CONSTRAINT ck_consultations_status
                CHECK (status IN ('pending', 'processing', 'supervising', 'closed', 'cancelled'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_consultations_student ON consultation.consultations "
        "(student_id, updated_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_consultations_unit ON consultation.consultations "
        "(unit_id, status, created_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_consultations_public ON consultation.consultations "
        "(status, visibility, closed_at DESC, id DESC)"
    )
    op.execute("CREATE INDEX ix_consultations_claimed ON consultation.consultations (claimed_by)")

    op.execute(
        """
        CREATE TABLE consultation.attachments (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            uploader_id BIGINT NOT NULL,
            original_name VARCHAR(255),
            storage_key VARCHAR(64) NOT NULL,
            mime VARCHAR(64) NOT NULL,
            size_bytes INTEGER NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_attachments_mime CHECK (mime IN ('image/jpeg', 'image/png')),
            CONSTRAINT uq_attachments_storage_key UNIQUE (storage_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_attachments_consultation ON consultation.attachments "
        "(consultation_id, sort_order, id)"
    )
    op.execute("CREATE INDEX ix_attachments_uploader ON consultation.attachments (uploader_id)")

    op.execute(
        """
        CREATE TABLE consultation.timeline_events (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            event_type VARCHAR(32) NOT NULL,
            actor_id BIGINT,
            actor_role VARCHAR(16),
            actor_unit_id BIGINT,
            body TEXT,
            public_body TEXT,
            reason TEXT,
            visibility VARCHAR(16) NOT NULL DEFAULT 'internal',
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            request_id VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_timeline_events_visibility CHECK (visibility IN ('public', 'internal'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_timeline_events_consultation ON consultation.timeline_events "
        "(consultation_id, id)"
    )

    op.execute(
        """
        CREATE TABLE consultation.contact_records (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            recorder_id BIGINT NOT NULL,
            method VARCHAR(16) NOT NULL,
            result TEXT NOT NULL,
            is_public BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_contact_records_method
                CHECK (method IN ('phone', 'sms', 'email', 'onsite', 'other'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_contact_records_consultation ON consultation.contact_records "
        "(consultation_id, id)"
    )

    op.execute(
        """
        CREATE TABLE consultation.evaluations (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            kind VARCHAR(16) NOT NULL,
            student_id BIGINT NOT NULL,
            rating SMALLINT NOT NULL,
            comment TEXT,
            is_public BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_evaluations_kind CHECK (kind IN ('initial', 'follow_up')),
            CONSTRAINT ck_evaluations_rating CHECK (rating BETWEEN 1 AND 5),
            CONSTRAINT uq_evaluations_consultation_kind UNIQUE (consultation_id, kind)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE consultation.rectifications (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            round INTEGER NOT NULL,
            initiator VARCHAR(16) NOT NULL,
            initiator_id BIGINT NOT NULL,
            description TEXT NOT NULL,
            resolution TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at TIMESTAMPTZ,
            CONSTRAINT ck_rectifications_initiator CHECK (initiator IN ('student', 'unit')),
            CONSTRAINT uq_rectifications_consultation_round UNIQUE (consultation_id, round)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE consultation.faq_nominations (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            unit_id BIGINT NOT NULL,
            proposer_id BIGINT NOT NULL,
            reason TEXT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            decided_by BIGINT,
            decided_at TIMESTAMPTZ,
            decision_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_faq_nominations_status
                CHECK (status IN ('pending', 'approved', 'rejected'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_faq_nominations_status ON consultation.faq_nominations "
        "(status, consultation_id)"
    )
    op.execute("CREATE INDEX ix_faq_nominations_unit ON consultation.faq_nominations (unit_id)")

    op.execute(
        """
        CREATE TABLE consultation.privacy_requests (
            id BIGSERIAL PRIMARY KEY,
            consultation_id BIGINT NOT NULL
                REFERENCES consultation.consultations (id) ON DELETE CASCADE,
            requester_id BIGINT NOT NULL,
            requester_role VARCHAR(16) NOT NULL,
            request_type VARCHAR(24) NOT NULL,
            reason TEXT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            decided_by BIGINT,
            decided_at TIMESTAMPTZ,
            decision_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_privacy_requests_type
                CHECK (request_type IN ('redact', 'visibility_change')),
            CONSTRAINT ck_privacy_requests_status
                CHECK (status IN ('pending', 'approved', 'rejected')),
            CONSTRAINT ck_privacy_requests_role
                CHECK (requester_role IN ('student', 'staff', 'admin'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_privacy_requests_status ON consultation.privacy_requests "
        "(status, consultation_id)"
    )
    op.execute(
        "CREATE INDEX ix_privacy_requests_requester ON consultation.privacy_requests (requester_id)"
    )

    op.execute(
        """
        CREATE TABLE consultation.outbox_events (
            id BIGSERIAL PRIMARY KEY,
            event_type VARCHAR(64) NOT NULL,
            aggregate_type VARCHAR(32) NOT NULL DEFAULT 'consultation',
            aggregate_id BIGINT NOT NULL,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            published_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_outbox_events_pending ON consultation.outbox_events "
        "(published_at, id)"
    )
    op.execute(
        "CREATE INDEX ix_outbox_events_aggregate ON consultation.outbox_events (aggregate_id)"
    )


def downgrade() -> None:
    for table in (
        "outbox_events",
        "privacy_requests",
        "faq_nominations",
        "rectifications",
        "evaluations",
        "contact_records",
        "timeline_events",
        "attachments",
        "consultations",
    ):
        op.execute(f"DROP TABLE IF EXISTS consultation.{table} CASCADE")
