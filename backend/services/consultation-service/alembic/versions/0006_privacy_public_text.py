"""FR-21: privacy request withdrawal and public copies for contacts/evaluations.

revision: 0006_privacy_public_text
down_revision: 0005_image_redaction

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0006_privacy_public_text"
down_revision = "0005_image_redaction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE consultation.contact_records ADD COLUMN public_result TEXT")
    op.execute(
        "UPDATE consultation.contact_records SET public_result = result "
        "WHERE is_public = TRUE"
    )
    op.execute("ALTER TABLE consultation.evaluations ADD COLUMN public_comment TEXT")
    op.execute(
        "UPDATE consultation.evaluations SET public_comment = comment "
        "WHERE is_public = TRUE AND comment IS NOT NULL"
    )
    op.execute(
        "ALTER TABLE consultation.privacy_requests "
        "DROP CONSTRAINT ck_privacy_requests_status"
    )
    op.execute(
        "ALTER TABLE consultation.privacy_requests "
        "ADD CONSTRAINT ck_privacy_requests_status "
        "CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn'))"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE consultation.privacy_requests SET status = 'rejected' "
        "WHERE status = 'withdrawn'"
    )
    op.execute(
        "ALTER TABLE consultation.privacy_requests "
        "DROP CONSTRAINT ck_privacy_requests_status"
    )
    op.execute(
        "ALTER TABLE consultation.privacy_requests "
        "ADD CONSTRAINT ck_privacy_requests_status "
        "CHECK (status IN ('pending', 'approved', 'rejected'))"
    )
    op.execute("ALTER TABLE consultation.evaluations DROP COLUMN IF EXISTS public_comment")
    op.execute(
        "ALTER TABLE consultation.contact_records DROP COLUMN IF EXISTS public_result"
    )
