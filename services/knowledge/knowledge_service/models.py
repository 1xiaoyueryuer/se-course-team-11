from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from knowledge_service.db import Base

QA_STATUSES = ("submitted", "replied", "closed")
EVENT_STATUSES = ("submitted", "replied", "closed", "followup")
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


class KnowledgeQa(Base):
    """One imported Yijiantong conversation: the original question plus its first reply."""

    __tablename__ = "knowledge_qa"
    __table_args__ = (
        UniqueConstraint("consultation_id", name="uq_knowledge_qa_consultation_id"),
        CheckConstraint(
            "status IN ('submitted', 'replied', 'closed')", name="ck_knowledge_qa_status"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    consultation_id: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["KnowledgeQaEvent"]] = relationship(
        "KnowledgeQaEvent",
        back_populates="qa",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="KnowledgeQaEvent.seq",
        lazy="selectin",
    )


class KnowledgeQaEvent(Base):
    __tablename__ = "knowledge_qa_events"
    __table_args__ = (
        UniqueConstraint("qa_id", "seq", name="uq_knowledge_qa_events_seq"),
        CheckConstraint(
            "status_code IN ('submitted', 'replied', 'closed', 'followup')",
            name="ck_knowledge_qa_events_status_code",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    qa_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("knowledge_qa.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status_code: Mapped[str] = mapped_column(String(16), nullable=False)
    status_text: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False)
    content_label: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("''"))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    qa: Mapped[KnowledgeQa] = relationship("KnowledgeQa", back_populates="events")
    images: Mapped[list["KnowledgeQaImage"]] = relationship(
        "KnowledgeQaImage",
        back_populates="event",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="KnowledgeQaImage.id",
        lazy="selectin",
    )


class KnowledgeQaImage(Base):
    __tablename__ = "knowledge_qa_images"
    __table_args__ = (
        CheckConstraint(
            "mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')",
            name="ck_knowledge_qa_images_mime",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    qa_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("knowledge_qa.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("knowledge_qa_events.id", ondelete="CASCADE"), nullable=False
    )
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    event: Mapped[KnowledgeQaEvent] = relationship("KnowledgeQaEvent", back_populates="images")


Index(
    "ix_knowledge_qa_unit_asked",
    KnowledgeQa.unit_name,
    KnowledgeQa.asked_at.desc(),
)
Index(
    "ix_knowledge_qa_status_asked",
    KnowledgeQa.status,
    KnowledgeQa.asked_at.desc(),
)
Index("ix_knowledge_qa_asked", KnowledgeQa.asked_at.desc(), KnowledgeQa.id.desc())
Index("ix_knowledge_qa_events_qa_seq", KnowledgeQaEvent.qa_id, KnowledgeQaEvent.seq)
Index("ix_knowledge_qa_images_qa", KnowledgeQaImage.qa_id)
