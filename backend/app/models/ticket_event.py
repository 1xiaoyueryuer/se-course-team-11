from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.ticket import Ticket
from app.models.unit import Unit


class TicketEvent(Base):
    __tablename__ = "ticket_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('submit', 'accept', 'reply', 'close')",
            name="ck_ticket_events_event_type",
        ),
        CheckConstraint(
            "status_after IN ('submitted', 'processing', 'replied', 'closed')",
            name="ck_ticket_events_status_after",
        ),
        CheckConstraint("event_type <> 'reply' OR content IS NOT NULL", name="ck_ticket_events_reply_content"),
        CheckConstraint(
            "content IS NULL OR char_length(content) <= 2000",
            name="ck_ticket_events_content_length",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status_after: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    actor_unit_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("units.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ticket: Mapped[Ticket] = relationship("Ticket", back_populates="events")
    actor_unit: Mapped[Unit] = relationship("Unit", lazy="joined")


Index("ix_ticket_events_ticket_created", TicketEvent.ticket_id, TicketEvent.created_at, TicketEvent.id)
