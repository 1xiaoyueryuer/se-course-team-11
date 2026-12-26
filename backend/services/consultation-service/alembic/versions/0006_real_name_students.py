"""FR-05: optional real-name display to other students.

revision: 0006_real_name_students
down_revision: 0005_image_redaction

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0006_real_name_students"
down_revision = "0005_image_redaction"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.consultations ADD COLUMN "
        "show_real_name_to_students BOOLEAN NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE consultation.consultations ADD COLUMN "
        "public_author_name VARCHAR(64)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE consultation.consultations DROP COLUMN public_author_name"
    )
    op.execute(
        "ALTER TABLE consultation.consultations DROP COLUMN show_real_name_to_students"
    )
