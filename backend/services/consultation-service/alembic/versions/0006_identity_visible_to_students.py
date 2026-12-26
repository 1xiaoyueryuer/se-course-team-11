"""FR-05: add opt-in real-name display to other students on consultations.

revision: 0006_identity_visible_students (<= 32 chars for alembic_version.version_num)
down_revision: 0005_image_redaction

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0006_identity_visible_students"
down_revision = "0005_image_redaction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.consultations "
        "ADD COLUMN identity_visible_to_students BOOLEAN NOT NULL DEFAULT FALSE"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.consultations "
        "DROP COLUMN IF EXISTS identity_visible_to_students"
    )
