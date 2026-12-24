"""智能问答服务的表模型（只属于 ai schema）。

跨服务引用只用整数 ID＋名称快照；导入语料原样保存（供来源浏览），
检索与引用只走 ``knowledge_documents``。评价文字不入任何检索字段。
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from ai_service.db import metadata


class Base(DeclarativeBase):
    metadata = metadata


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ImportedConsultation(Base):
    """导入的意见通咨询原样记录（仅来源浏览用，不参与检索）。"""

    __tablename__ = "imported_consultations"
    __table_args__ = (
        UniqueConstraint("consultation_id", name="uq_imported_consultations_consultation_id"),
        CheckConstraint(
            "status IN ('submitted', 'replied', 'closed')",
            name="ck_imported_consultations_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    events: Mapped[list["ImportedEvent"]] = relationship(
        "ImportedEvent",
        back_populates="consultation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ImportedEvent.seq",
        lazy="selectin",
    )


class ImportedEvent(Base):
    """导入咨询的时间线节点（已提交／已回复／已评价／追问原样保存）。"""

    __tablename__ = "imported_events"
    __table_args__ = (
        UniqueConstraint("imported_id", "seq", name="uq_imported_events_seq"),
        CheckConstraint(
            "status_code IN ('submitted', 'replied', 'closed', 'followup')",
            name="ck_imported_events_status_code",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    imported_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.imported_consultations.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status_code: Mapped[str] = mapped_column(String(16), nullable=False)
    status_text: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unit_label: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False)
    content_label: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("''"))
    content: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    consultation: Mapped[ImportedConsultation] = relationship(
        "ImportedConsultation", back_populates="events"
    )
    images: Mapped[list["ImportedImage"]] = relationship(
        "ImportedImage",
        back_populates="event",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ImportedImage.id",
        lazy="selectin",
    )


class ImportedImage(Base):
    """导入咨询的图片元数据（图片不 OCR、不入索引，仅供来源浏览按需取图）。"""

    __tablename__ = "imported_images"
    __table_args__ = (
        UniqueConstraint("storage_path", name="uq_imported_images_storage_path"),
        CheckConstraint(
            "mime IN ('image/jpeg', 'image/png', 'image/webp', 'image/gif')",
            name="ck_imported_images_mime",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    imported_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.imported_consultations.id", ondelete="CASCADE"), nullable=False
    )
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.imported_events.id", ondelete="CASCADE"), nullable=False
    )
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    event: Mapped[ImportedEvent] = relationship("ImportedEvent", back_populates="images")


class KnowledgeDocument(Base, TimestampMixin):
    """公开问答索引文档：检索与引用的唯一来源。

    导入快照（``imported_snapshot``）按整条咨询生成一条 ``conversation`` 文档；
    平台公开版本（``platform_public``）按公开事件维护 question／reply 文档。
    ``index_text`` 只含公开正文与答复（追问文本按用户确认纳入；评价一律排除）。
    """

    __tablename__ = "knowledge_documents"
    __table_args__ = (
        UniqueConstraint(
            "source_type", "consultation_id", "version", name="uq_knowledge_documents_source"
        ),
        CheckConstraint(
            "source_type IN ('imported_snapshot', 'platform_public')",
            name="ck_knowledge_documents_source_type",
        ),
        CheckConstraint(
            "doc_type IN ('conversation', 'question', 'reply', 'corrected_reply')",
            name="ck_knowledge_documents_doc_type",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    consultation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False, server_default=text("''"))
    title: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    question_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    reply_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    followup_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    index_text: Mapped[str] = mapped_column(Text, nullable=False)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    embedding: Mapped[list | None] = mapped_column(JSONB)
    embedding_model: Mapped[str | None] = mapped_column(String(64))


class AiConversation(Base, TimestampMixin):
    """学生与 AI 助手的一次会话（逻辑删除，不物理删）。"""

    __tablename__ = "ai_conversations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    messages: Mapped[list["AiMessage"]] = relationship(
        "AiMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AiMessage.id",
        lazy="selectin",
    )


class AiMessage(Base):
    """会话内的一条消息；assistant 消息记录生成状态与是否基于公开依据。"""

    __tablename__ = "ai_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_messages_role"),
        CheckConstraint(
            "generation_status IN ('completed', 'stopped', 'failed')",
            name="ck_ai_messages_generation_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.ai_conversations.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    generation_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'completed'")
    )
    has_basis: Mapped[bool | None] = mapped_column(Boolean)
    error_message: Mapped[str | None] = mapped_column(String(500))
    model: Mapped[str | None] = mapped_column(String(64))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation: Mapped[AiConversation] = relationship(
        "AiConversation", back_populates="messages"
    )
    citations: Mapped[list["AiCitation"]] = relationship(
        "AiCitation",
        back_populates="message",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AiCitation.rank",
        lazy="selectin",
    )
    feedback: Mapped["AiFeedback | None"] = relationship(
        "AiFeedback",
        back_populates="message",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )


class AiCitation(Base):
    """回答引用：与实际送模型的命中文档绑定保存（含来源快照，防后续失效后不可解析）。"""

    __tablename__ = "ai_citations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.ai_messages.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.knowledge_documents.id"), nullable=False
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    rrf_score: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    referenced: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    consultation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(100), nullable=False, server_default=text("''"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    snippet: Mapped[str] = mapped_column(String(300), nullable=False, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    message: Mapped[AiMessage] = relationship("AiMessage", back_populates="citations")


class AiFeedback(Base, TimestampMixin):
    """学生对某条 AI 消息的赞／踩；一个用户每消息至多一条，重复提交为更新。"""

    __tablename__ = "ai_feedback"
    __table_args__ = (
        UniqueConstraint("message_id", "user_id", name="uq_ai_feedback_message_user"),
        CheckConstraint("rating IN ('up', 'down')", name="ck_ai_feedback_rating"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ai.ai_messages.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rating: Mapped[str] = mapped_column(String(8), nullable=False)

    message: Mapped[AiMessage] = relationship("AiMessage", back_populates="feedback")


class IndexEvent(Base):
    """消费的公开事件登记（幂等去重）。"""

    __tablename__ = "index_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_index_events_event_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    consultation_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict | None] = mapped_column(JSONB)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


Index(
    "ix_imported_consultations_unit",
    ImportedConsultation.unit_name,
    ImportedConsultation.asked_at.desc(),
    ImportedConsultation.id.desc(),
)
Index(
    "ix_imported_consultations_status",
    ImportedConsultation.status,
    ImportedConsultation.id.desc(),
)
Index(
    "ix_knowledge_documents_active",
    KnowledgeDocument.source_type,
    KnowledgeDocument.is_active,
    KnowledgeDocument.id,
)
Index(
    "ix_ai_conversations_student",
    AiConversation.student_id,
    AiConversation.updated_at.desc(),
    AiConversation.id.desc(),
)
Index("ix_ai_messages_conversation", AiMessage.conversation_id, AiMessage.id)
Index("ix_ai_citations_message", AiCitation.message_id, AiCitation.rank)
