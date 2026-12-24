"""智能问答服务基线业务表：导入语料、公开问答索引、会话、消息、引用、反馈与索引事件。

revision: 0002_ai_qa
down_revision: 0001_idempotency_records
"""

from alembic import op

revision = "0002_ai_qa"
down_revision = "0001_idempotency_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 导入语料（原样保存，供来源浏览；不参与检索，检索只看 knowledge_documents）──
    op.execute(
        """
        CREATE TABLE ai.imported_consultations (
            id BIGSERIAL PRIMARY KEY,
            consultation_id VARCHAR(32) NOT NULL,
            unit_name VARCHAR(100) NOT NULL,
            status VARCHAR(16) NOT NULL,
            question TEXT NOT NULL,
            answer TEXT,
            asked_at TIMESTAMPTZ,
            answered_at TIMESTAMPTZ,
            source_url TEXT NOT NULL,
            collected_at TIMESTAMPTZ NOT NULL,
            event_count INTEGER NOT NULL DEFAULT 0,
            image_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_imported_consultations_status
                CHECK (status IN ('submitted', 'replied', 'closed')),
            CONSTRAINT uq_imported_consultations_consultation_id UNIQUE (consultation_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_imported_consultations_unit ON ai.imported_consultations (unit_name, asked_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_imported_consultations_status ON ai.imported_consultations (status, id DESC)"
    )

    op.execute(
        """
        CREATE TABLE ai.imported_events (
            id BIGSERIAL PRIMARY KEY,
            imported_id BIGINT NOT NULL REFERENCES ai.imported_consultations (id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            status_code VARCHAR(16) NOT NULL,
            status_text VARCHAR(32) NOT NULL,
            occurred_at TIMESTAMPTZ,
            unit_label VARCHAR(32) NOT NULL,
            unit_name VARCHAR(100) NOT NULL,
            content_label VARCHAR(32) NOT NULL DEFAULT '',
            content TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_imported_events_status_code
                CHECK (status_code IN ('submitted', 'replied', 'closed', 'followup')),
            CONSTRAINT uq_imported_events_seq UNIQUE (imported_id, seq)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_imported_events_imported ON ai.imported_events (imported_id, seq)"
    )

    op.execute(
        """
        CREATE TABLE ai.imported_images (
            id BIGSERIAL PRIMARY KEY,
            imported_id BIGINT NOT NULL REFERENCES ai.imported_consultations (id) ON DELETE CASCADE,
            event_id BIGINT NOT NULL REFERENCES ai.imported_events (id) ON DELETE CASCADE,
            storage_path VARCHAR(255) NOT NULL,
            original_name VARCHAR(255) NOT NULL,
            mime VARCHAR(64) NOT NULL,
            byte_size INTEGER NOT NULL,
            sha256 VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_imported_images_mime
                CHECK (mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')),
            CONSTRAINT uq_imported_images_storage_path UNIQUE (storage_path)
        )
        """
    )
    op.execute("CREATE INDEX ix_imported_images_imported ON ai.imported_images (imported_id)")

    # ── 公开问答索引文档：检索与引用的唯一来源 ──
    op.execute(
        """
        CREATE TABLE ai.knowledge_documents (
            id BIGSERIAL PRIMARY KEY,
            source_type VARCHAR(32) NOT NULL,
            doc_type VARCHAR(32) NOT NULL,
            consultation_id VARCHAR(64) NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            unit_name VARCHAR(100) NOT NULL DEFAULT '',
            title VARCHAR(200) NOT NULL DEFAULT '',
            question_text TEXT NOT NULL DEFAULT '',
            reply_text TEXT NOT NULL DEFAULT '',
            followup_text TEXT NOT NULL DEFAULT '',
            index_text TEXT NOT NULL,
            asked_at TIMESTAMPTZ,
            published_at TIMESTAMPTZ,
            source_url TEXT NOT NULL DEFAULT '',
            content_hash VARCHAR(64) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            embedding JSONB,
            embedding_model VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_knowledge_documents_source_type
                CHECK (source_type IN ('imported_snapshot', 'platform_public')),
            CONSTRAINT ck_knowledge_documents_doc_type
                CHECK (doc_type IN ('conversation', 'question', 'reply', 'corrected_reply')),
            CONSTRAINT uq_knowledge_documents_source UNIQUE (source_type, consultation_id, version)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_knowledge_documents_active ON ai.knowledge_documents (source_type, is_active, id)"
    )

    # ── AI 会话、消息、引用、反馈 ──
    op.execute(
        """
        CREATE TABLE ai.ai_conversations (
            id BIGSERIAL PRIMARY KEY,
            student_id BIGINT NOT NULL,
            title VARCHAR(120) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_ai_conversations_student ON ai.ai_conversations (student_id, updated_at DESC, id DESC)"
    )

    op.execute(
        """
        CREATE TABLE ai.ai_messages (
            id BIGSERIAL PRIMARY KEY,
            conversation_id BIGINT NOT NULL REFERENCES ai.ai_conversations (id) ON DELETE CASCADE,
            role VARCHAR(16) NOT NULL,
            content TEXT NOT NULL,
            generation_status VARCHAR(16) NOT NULL DEFAULT 'completed',
            has_basis BOOLEAN,
            error_message VARCHAR(500),
            model VARCHAR(64),
            latency_ms INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_ai_messages_role CHECK (role IN ('user', 'assistant')),
            CONSTRAINT ck_ai_messages_generation_status
                CHECK (generation_status IN ('completed', 'stopped', 'failed'))
        )
        """
    )
    op.execute("CREATE INDEX ix_ai_messages_conversation ON ai.ai_messages (conversation_id, id)")

    op.execute(
        """
        CREATE TABLE ai.ai_citations (
            id BIGSERIAL PRIMARY KEY,
            message_id BIGINT NOT NULL REFERENCES ai.ai_messages (id) ON DELETE CASCADE,
            document_id BIGINT NOT NULL REFERENCES ai.knowledge_documents (id),
            rank INTEGER NOT NULL,
            rrf_score NUMERIC(9,6) NOT NULL,
            referenced BOOLEAN NOT NULL DEFAULT FALSE,
            consultation_id VARCHAR(64) NOT NULL,
            unit_name VARCHAR(100) NOT NULL DEFAULT '',
            published_at TIMESTAMPTZ,
            source_url TEXT NOT NULL DEFAULT '',
            snippet VARCHAR(300) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_ai_citations_message ON ai.ai_citations (message_id, rank)")

    op.execute(
        """
        CREATE TABLE ai.ai_feedback (
            id BIGSERIAL PRIMARY KEY,
            message_id BIGINT NOT NULL REFERENCES ai.ai_messages (id) ON DELETE CASCADE,
            user_id BIGINT NOT NULL,
            rating VARCHAR(8) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_ai_feedback_rating CHECK (rating IN ('up', 'down')),
            CONSTRAINT uq_ai_feedback_message_user UNIQUE (message_id, user_id)
        )
        """
    )

    # ── 索引事件去重（内部接口幂等）──
    op.execute(
        """
        CREATE TABLE ai.index_events (
            id BIGSERIAL PRIMARY KEY,
            event_id VARCHAR(64) NOT NULL,
            action VARCHAR(32) NOT NULL,
            consultation_id VARCHAR(64),
            payload JSONB,
            processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_index_events_event_id UNIQUE (event_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai.index_events")
    op.execute("DROP TABLE IF EXISTS ai.ai_feedback")
    op.execute("DROP TABLE IF EXISTS ai.ai_citations")
    op.execute("DROP TABLE IF EXISTS ai.ai_messages")
    op.execute("DROP TABLE IF EXISTS ai.ai_conversations")
    op.execute("DROP TABLE IF EXISTS ai.knowledge_documents")
    op.execute("DROP TABLE IF EXISTS ai.imported_images")
    op.execute("DROP TABLE IF EXISTS ai.imported_events")
    op.execute("DROP TABLE IF EXISTS ai.imported_consultations")
