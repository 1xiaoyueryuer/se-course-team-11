"""Merge identity visibility and privacy public text heads.

revision: 0007_merge_identity_privacy
down_revisions: 0006_identity_visible_students, 0006_privacy_public_text

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

revision = "0007_merge_identity_privacy"
down_revision = ("0006_identity_visible_students", "0006_privacy_public_text")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
