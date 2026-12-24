"""FR-21: separate original and public redacted image copies.

revision: 0005_image_redaction
down_revision: 0004_sensitive_findings

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0005_image_redaction"
down_revision = "0004_sensitive_findings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.attachments ADD COLUMN public_storage_key VARCHAR(64)"
    )
    op.execute("ALTER TABLE consultation.attachments ADD COLUMN public_mime VARCHAR(64)")
    op.execute(
        "ALTER TABLE consultation.attachments ADD COLUMN public_size_bytes INTEGER"
    )
    op.execute(
        "ALTER TABLE consultation.attachments ADD COLUMN redacted_at TIMESTAMPTZ"
    )
    op.execute("ALTER TABLE consultation.attachments ADD COLUMN redacted_by BIGINT")
    op.execute("ALTER TABLE consultation.attachments ADD COLUMN redaction_reason TEXT")
    op.execute(
        "ALTER TABLE consultation.attachments ADD CONSTRAINT "
        "uq_attachments_public_storage_key UNIQUE (public_storage_key)"
    )
    op.execute(
        "ALTER TABLE consultation.attachments ADD CONSTRAINT "
        "ck_attachments_public_mime "
        "CHECK (public_mime IN ('image/jpeg', 'image/png'))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.attachments "
        "DROP CONSTRAINT IF EXISTS ck_attachments_public_mime"
    )
    op.execute(
        "ALTER TABLE consultation.attachments "
        "DROP CONSTRAINT IF EXISTS uq_attachments_public_storage_key"
    )
    op.execute(
        "ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS redaction_reason"
    )
    op.execute("ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS redacted_by")
    op.execute("ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS redacted_at")
    op.execute(
        "ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS public_size_bytes"
    )
    op.execute("ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS public_mime")
    op.execute(
        "ALTER TABLE consultation.attachments DROP COLUMN IF EXISTS public_storage_key"
    )
