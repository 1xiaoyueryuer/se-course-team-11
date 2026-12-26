"""咨询办理服务的表模型（只属于 consultation schema）。

跨服务引用只用整数 ID＋名称快照：本服务不读写 identity／directory 的表。
正文与公开版本分开存放（``content`` 为内部原文，``public_content`` 为公开版本），
打码审批只替换公开版本，原文保留给授权人员追溯。
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from consultation_service.db import metadata

CONSULTATION_TYPES = ("consultation", "suggestion", "complaint", "repair")
VISIBILITIES = ("public", "restricted")
STATUSES = ("pending", "processing", "supervising", "closed", "cancelled")
SENSITIVE_SOURCE_TYPES = ("public_content", "timeline_event", "final_reply")
SENSITIVE_STATUSES = ("pending", "resolved", "ignored", "superseded")
SENSITIVE_ACTIONS = ("redact", "restrict", "ignore")
PRIVACY_STATUSES = ("pending", "approved", "rejected", "withdrawn")


class Base(DeclarativeBase):
    metadata = metadata


def _in_list(column: str, values: tuple[str, ...]) -> str:
    joined = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({joined})"


class Consultation(Base):
    """咨询容器：四类共用同一组字段，差异由主题体现。"""

    __tablename__ = "consultations"
    __table_args__ = (
        CheckConstraint(_in_list("type", CONSULTATION_TYPES), name="ck_consultations_type"),
        CheckConstraint(_in_list("visibility", VISIBILITIES), name="ck_consultations_visibility"),
        CheckConstraint(_in_list("status", STATUSES), name="ck_consultations_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    topic_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    topic_name: Mapped[str] = mapped_column(String(128), nullable=False)
    unit_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_name: Mapped[str] = mapped_column(String(128), nullable=False)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    public_content: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="restricted")
    identity_visible_to_unit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    identity_visible_to_students: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    phone_included: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    phone_snapshot: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    claimed_by: Mapped[int | None] = mapped_column(BigInteger)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    final_reply: Mapped[str | None] = mapped_column(Text)
    first_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_due_at: Mapped[date | None] = mapped_column(Date)
    # 每次开始或重启一个办理阶段加 1；与规则版本一起作为自动督办去重标识。
    stage_no: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # 阶段开始时采用的时限规则版本，之后修改默认时限不追溯旧阶段。
    stage_rule_version: Mapped[int | None] = mapped_column(Integer)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Attachment(Base):
    """图片元数据；``consultation_id`` 为空表示学生刚上传、尚未提交。

    ``storage_key`` 永远是原始图片，只给授权角色读取；管理员确认图片打码后，
    遮挡后的公开副本单独存到 ``public_storage_key``，原图不被覆盖。
    """

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(_in_list("mime", ("image/jpeg", "image/png")), name="ck_attachments_mime"),
        CheckConstraint(
            _in_list("public_mime", ("image/jpeg", "image/png")),
            name="ck_attachments_public_mime",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE")
    )
    uploader_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    mime: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 公开遮挡副本：未打码时为空；重置打码时生成新键，旧公开副本不再对外可读。
    public_storage_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    public_mime: Mapped[str | None] = mapped_column(String(64))
    public_size_bytes: Mapped[int | None] = mapped_column(Integer)
    redacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redacted_by: Mapped[int | None] = mapped_column(BigInteger)
    redaction_reason: Mapped[str | None] = mapped_column(Text)
    # 编辑时移除的图片保留元数据与时间，不物理删除，以满足历史保留要求。
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimelineEvent(Base):
    """时间线：状态变更、编辑、追加、进展、答复、联系、评价、整改等。

    ``body`` 是内部原文，``public_body`` 是允许对外（学生／公开厅）看到的内容；
    ``visibility=public`` 的事件才会进入公开详情。
    """

    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(BigInteger)
    actor_role: Mapped[str | None] = mapped_column(String(16))
    actor_unit_id: Mapped[int | None] = mapped_column(BigInteger)
    body: Mapped[str | None] = mapped_column(Text)
    public_body: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, default="internal")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ContactRecord(Base):
    """联系记录：只存方式与结果，不保存电话号码本身。"""

    __tablename__ = "contact_records"
    __table_args__ = (
        CheckConstraint(
            _in_list("method", ("phone", "sms", "email", "onsite", "other")),
            name="ck_contact_records_method",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    recorder_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    # 公开版本；打码只改这里，内部 result 保留追溯。
    public_result: Mapped[str | None] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Evaluation(Base):
    """评价：每咨询最多一条首次评价 + 一条追评，不提供更新与删除。"""

    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("consultation_id", "kind", name="uq_evaluations_consultation_kind"),
        CheckConstraint(_in_list("kind", ("initial", "follow_up")), name="ck_evaluations_kind"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_evaluations_rating"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    student_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    # 公开版本；打码只改这里，内部 comment 保留追溯。
    public_comment: Mapped[str | None] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Rectification(Base):
    """整改：学生反馈未解决或单位主动整改，可多轮。"""

    __tablename__ = "rectifications"
    __table_args__ = (
        CheckConstraint(
            _in_list("initiator", ("student", "unit")), name="ck_rectifications_initiator"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    initiator: Mapped[str] = mapped_column(String(16), nullable=False)
    initiator_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FaqNomination(Base):
    """常见问题标记申请：部门提交，学校管理员审批。"""

    __tablename__ = "faq_nominations"
    __table_args__ = (
        CheckConstraint(
            _in_list("status", ("pending", "approved", "rejected")),
            name="ck_faq_nominations_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    unit_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    proposer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    decided_by: Mapped[int | None] = mapped_column(BigInteger)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PrivacyRequest(Base):
    """隐私／可见范围申请：学生本人或目标单位提出，学校管理员审批后执行。"""

    __tablename__ = "privacy_requests"
    __table_args__ = (
        CheckConstraint(
            _in_list("request_type", ("redact", "visibility_change")),
            name="ck_privacy_requests_type",
        ),
        CheckConstraint(
            _in_list("status", PRIVACY_STATUSES),
            name="ck_privacy_requests_status",
        ),
        CheckConstraint(
            _in_list("requester_role", ("student", "staff", "admin")),
            name="ck_privacy_requests_role",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    requester_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    requester_role: Mapped[str] = mapped_column(String(16), nullable=False)
    request_type: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    decided_by: Mapped[int | None] = mapped_column(BigInteger)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SensitiveFinding(Base):
    """敏感信息自动识别提示：只记录疑似命中，等待学校管理员人工确认。"""

    __tablename__ = "sensitive_findings"
    __table_args__ = (
        CheckConstraint(
            _in_list("source_type", SENSITIVE_SOURCE_TYPES),
            name="ck_sensitive_findings_source_type",
        ),
        CheckConstraint(
            _in_list("status", SENSITIVE_STATUSES),
            name="ck_sensitive_findings_status",
        ),
        CheckConstraint(
            _in_list("resolution_action", SENSITIVE_ACTIONS),
            name="ck_sensitive_findings_action",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[int | None] = mapped_column(BigInteger)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    matches: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    resolution_action: Mapped[str | None] = mapped_column(String(16))
    resolved_by: Mapped[int | None] = mapped_column(BigInteger)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OutboxEvent(Base):
    """事务性 outbox：由 M4 的通知／分析／AI 消费；载荷不携带电话。"""

    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(32), nullable=False, default="consultation")
    aggregate_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # notification 消费者自己的确认标记；其他消费者后续使用各自的确认位置。
    notification_consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Supervision(Base):
    """自动督办业务记录：由 consultation 在超时转督办中时原子创建。"""

    __tablename__ = "supervisions"
    __table_args__ = (
        CheckConstraint(
            _in_list("trigger_type", ("timeout",)), name="ck_supervisions_trigger_type"
        ),
        CheckConstraint(
            _in_list("status", ("open", "resolved")), name="ck_supervisions_status"
        ),
        UniqueConstraint("dedup_key", name="uq_supervisions_dedup_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    consultation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False
    )
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False, default="timeout")
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_no: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    dedup_key: Mapped[str] = mapped_column(String(128), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
