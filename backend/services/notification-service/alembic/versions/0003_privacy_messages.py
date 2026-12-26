"""FR-21: allow privacy decision result messages.

revision: 0003_privacy_messages
down_revision: 0002_messages

ASCII only on purpose: alembic reads this file under a legacy locale.
"""

from alembic import op

revision = "0003_privacy_messages"
down_revision = "0002_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE notification.messages DROP CONSTRAINT ck_messages_type")
    op.execute(
        "ALTER TABLE notification.messages ADD CONSTRAINT ck_messages_type "
        "CHECK (message_type IN "
        "('consultation_closed', 'supervision_timeout', 'privacy_decided'))"
    )


def downgrade() -> None:
    op.execute("UPDATE notification.messages SET message_type = 'consultation_closed' "
               "WHERE message_type = 'privacy_decided'")
    op.execute("ALTER TABLE notification.messages DROP CONSTRAINT ck_messages_type")
    op.execute(
        "ALTER TABLE notification.messages ADD CONSTRAINT ck_messages_type "
        "CHECK (message_type IN ('consultation_closed', 'supervision_timeout'))"
    )
