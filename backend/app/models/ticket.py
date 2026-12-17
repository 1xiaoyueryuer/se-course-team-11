from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Identity, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.unit import Unit
from app.models.user import User


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("public_no", name="uq_tickets_public_no"),
        CheckConstraint(
            "status IN ('submitted', 'processing', 'replied', 'closed')",
            name="ck_tickets_status",
        ),
        CheckConstraint("char_length(content) BETWEEN 10 AND 2000", name="ck_tickets_content_length"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    public_no: Mapped[str] = mapped_column(
        String(16),
        Computed("'BZ-' || lpad(id::text, 8, '0')", persisted=True),
        nullable=False,
    )
    student_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    unit_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("units.id"), nullable=False)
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

    student: Mapped[User] = relationship("User", lazy="joined")
    unit: Mapped[Unit] = relationship("Unit", lazy="joined")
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


Index(
    "ix_tickets_unit_status_created",
    Ticket.unit_id,
    Ticket.status,
    Ticket.created_at.desc(),
)
Index("ix_tickets_student_created", Ticket.student_id, Ticket.created_at.desc())
Index("ix_tickets_status_created", Ticket.status, Ticket.created_at.desc())
