"""目录服务基线业务表：单位、主题、关联、工作日历、答复时限设置与变更审计。

revision: 0002_directory
down_revision: 0001_idempotency_records
"""

from alembic import op

revision = "0002_directory"
down_revision = "0001_idempotency_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE directory.units (
            id BIGSERIAL PRIMARY KEY,
            code VARCHAR(64) NOT NULL,
            name VARCHAR(128) NOT NULL,
            kind VARCHAR(16) NOT NULL,
            description TEXT,
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            source VARCHAR(32) NOT NULL DEFAULT 'admin',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by BIGINT,
            updated_by BIGINT,
            CONSTRAINT ck_units_kind CHECK (kind IN ('department', 'college')),
            CONSTRAINT ck_units_source CHECK (source IN ('admin', 'simulation_snapshot')),
            CONSTRAINT uq_units_code UNIQUE (code),
            CONSTRAINT uq_units_name UNIQUE (name)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_units_active_sort ON directory.units (is_active, sort_order, id)"
    )

    op.execute(
        """
        CREATE TABLE directory.topics (
            id BIGSERIAL PRIMARY KEY,
            code VARCHAR(64) NOT NULL,
            name VARCHAR(128) NOT NULL,
            description TEXT,
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by BIGINT,
            updated_by BIGINT,
            CONSTRAINT uq_topics_code UNIQUE (code),
            CONSTRAINT uq_topics_name UNIQUE (name)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_topics_active_sort ON directory.topics (is_active, sort_order, id)"
    )

    op.execute(
        """
        CREATE TABLE directory.topic_units (
            id BIGSERIAL PRIMARY KEY,
            topic_id BIGINT NOT NULL REFERENCES directory.topics (id) ON DELETE CASCADE,
            unit_id BIGINT NOT NULL REFERENCES directory.units (id) ON DELETE CASCADE,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by BIGINT,
            updated_by BIGINT,
            CONSTRAINT uq_topic_units_pair UNIQUE (topic_id, unit_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_topic_units_unit_id ON directory.topic_units (unit_id)")

    op.execute(
        """
        CREATE TABLE directory.calendar_rules (
            id BIGSERIAL PRIMARY KEY,
            date DATE NOT NULL,
            is_workday BOOLEAN NOT NULL,
            note VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by BIGINT,
            updated_by BIGINT,
            CONSTRAINT uq_calendar_rules_date UNIQUE (date)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE directory.deadline_settings (
            id BIGSERIAL PRIMARY KEY,
            version INTEGER NOT NULL,
            workdays INTEGER NOT NULL DEFAULT 3,
            effective_from DATE,
            note VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by BIGINT,
            updated_by BIGINT,
            CONSTRAINT ck_deadline_settings_workdays CHECK (workdays BETWEEN 1 AND 30),
            CONSTRAINT uq_deadline_settings_version UNIQUE (version)
        )
        """
    )
    # 需求默认：3 个工作日。这里写入版本 1，使服务在任何环境下都有可用规则。
    op.execute(
        """
        INSERT INTO directory.deadline_settings (version, workdays, note)
        VALUES (1, 3, '默认答复时限：3 个工作日')
        """
    )

    op.execute(
        """
        CREATE TABLE directory.directory_audits (
            id BIGSERIAL PRIMARY KEY,
            actor_user_id BIGINT,
            entity_type VARCHAR(32) NOT NULL,
            entity_id BIGINT NOT NULL,
            action VARCHAR(32) NOT NULL,
            reason VARCHAR(200) NOT NULL,
            before_value JSONB,
            after_value JSONB,
            request_id VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_directory_audits_entity_type
                CHECK (entity_type IN ('unit', 'topic', 'topic_unit', 'calendar', 'deadline'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_directory_audits_entity ON directory.directory_audits (entity_type, entity_id, id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS directory.directory_audits")
    op.execute("DROP TABLE IF EXISTS directory.deadline_settings")
    op.execute("DROP TABLE IF EXISTS directory.calendar_rules")
    op.execute("DROP TABLE IF EXISTS directory.topic_units")
    op.execute("DROP TABLE IF EXISTS directory.topics")
    op.execute("DROP TABLE IF EXISTS directory.units")
