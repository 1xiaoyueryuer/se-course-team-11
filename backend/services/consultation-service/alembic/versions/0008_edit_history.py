"""Keep removed attachments for consultation edit history.

revision: 0008_edit_history
down_revision: 0007_merge_identity_privacy

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_edit_history"
down_revision = "0007_merge_identity_privacy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("attachments", "removed_at")
