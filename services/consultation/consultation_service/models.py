from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from consultation_service.db import Base


class Ticket(Base):
    """Student question. student_id / unit_id reference the identity service, not local FKs."""

    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("public_no", name="uq_tickets_public_no"),
        CheckConstraint(
            "status IN ('submitted', 'processing', 'replied', 'closed')",
            name="ck_tickets_status",
        ),
        CheckConstraint(
            "char_length(content) BETWEEN 10 AND 2000", name="ck_tickets_content_length"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_no: Mapped[str] = mapped_column(
        String(16),
        Computed("'BZ-' || lpad(id::text, 8, '0')", persisted=True),
        nullable=False,
    )
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'submitted'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    images: Mapped[list["TicketImage"]] = relationship(
        "TicketImage",
        back_populates="ticket",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TicketImage.id",
        lazy="selectin",
    )
    events: Mapped[list["TicketEvent"]] = relationship(
        "TicketEvent",
        back_populates="ticket",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TicketEvent.created_at, TicketEvent.id",
        lazy="selectin",
    )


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
        CheckConstraint(
            "event_type <> 'reply' OR content IS NOT NULL",
            name="ck_ticket_events_reply_content",
        ),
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
    actor_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_unit_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ticket: Mapped[Ticket] = relationship("Ticket", back_populates="events")


class TicketImage(Base):
    __tablename__ = "ticket_images"
    __table_args__ = (
        CheckConstraint(
            "mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')",
            name="ck_ticket_images_mime",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ticket: Mapped[Ticket] = relationship("Ticket", back_populates="images")


Index("ix_tickets_unit_status_created", Ticket.unit_id, Ticket.status, Ticket.created_at.desc())
Index("ix_tickets_student_created", Ticket.student_id, Ticket.created_at.desc())
Index("ix_tickets_status_created", Ticket.status, Ticket.created_at.desc())
Index(
    "ix_ticket_events_ticket_created",
    TicketEvent.ticket_id,
    TicketEvent.created_at.asc(),
    TicketEvent.id.asc(),
)
