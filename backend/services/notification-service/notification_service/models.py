"""通知服务的表模型（只属于 notification schema）。

消息只存安全文案与数字关联 ID；不复制咨询正文、学生电话或学号。
worker 的扫描、任务与 outbox 消费记录也在这个 schema，用于幂等、重试和观察失败。
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from notification_service.db import metadata

MESSAGE_TYPES = ("consultation_closed", "supervision_timeout", "privacy_decided")


class Base(DeclarativeBase):
    metadata = metadata


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "message_type IN ('consultation_closed', 'supervision_timeout', 'privacy_decided')",
            name="ck_messages_type",
        ),
        UniqueConstraint("dedup_key", name="uq_messages_dedup_key"),
        Index(
            "ix_messages_recipient_created",
            "recipient_user_id",
            "created_at",
            "id",
        ),
        Index("ix_messages_recipient_unread", "recipient_user_id", "read_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    recipient_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    recipient_role: Mapped[str] = mapped_column(String(16), nullable=False)
    message_type: Mapped[str] = mapped_column(String(32), nullable=False)
    consultation_id: Mapped[int | None] = mapped_column(BigInteger)
    supervision_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DispatchTask(Base):
    __tablename__ = "dispatch_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name="ck_dispatch_tasks_status"
        ),
        CheckConstraint("attempts >= 0", name="ck_dispatch_tasks_attempts"),
        UniqueConstraint("dedup_key", name="uq_dispatch_tasks_dedup_key"),
        Index("ix_dispatch_tasks_due", "status", "next_attempt_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="supervision_timeout"
    )
    dedup_key: Mapped[str] = mapped_column(String(200), nullable=False)
    consultation_id: Mapped[int | None] = mapped_column(BigInteger)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DeadlineScan(Base):
    __tablename__ = "deadline_scans"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'failed')", name="ck_deadline_scans_status"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rule_version: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    due_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_task_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ProcessedEvent(Base):
    """notification 已处理过的 consultation outbox 事件，保证至少一次投递不重复。"""

    __tablename__ = "processed_events"

    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
