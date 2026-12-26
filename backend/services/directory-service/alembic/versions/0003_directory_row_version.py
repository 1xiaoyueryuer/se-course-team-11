"""为目录单位与主题增加行级乐观锁版本列。

revision: 0003_directory_row_version
down_revision: 0002_directory
"""

from alembic import op

revision = "0003_directory_row_version"
down_revision = "0002_directory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE directory.units ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        """
        ALTER TABLE directory.units
        ADD CONSTRAINT ck_units_row_version CHECK (row_version >= 1)
        """
    )
    op.execute(
        "ALTER TABLE directory.topics ADD COLUMN row_version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        """
        ALTER TABLE directory.topics
        ADD CONSTRAINT ck_topics_row_version CHECK (row_version >= 1)
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE directory.topics DROP CONSTRAINT IF EXISTS ck_topics_row_version")
    op.execute("ALTER TABLE directory.topics DROP COLUMN IF EXISTS row_version")
    op.execute("ALTER TABLE directory.units DROP CONSTRAINT IF EXISTS ck_units_row_version")
    op.execute("ALTER TABLE directory.units DROP COLUMN IF EXISTS row_version")
