"""基础数据与目录服务的表模型（只属于 directory schema）。

跨服务引用只用整数 ID＋名称快照：本服务不读写 identity／consultation 的表。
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
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from directory_service.db import metadata


class Base(DeclarativeBase):
    metadata = metadata


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    created_by: Mapped[int | None] = mapped_column(BigInteger)
    updated_by: Mapped[int | None] = mapped_column(BigInteger)


class Unit(Base, TimestampMixin):
    """受理单位或学院。停用不删除，历史引用仍可解析出名称。"""

    __tablename__ = "units"
    __table_args__ = (
        CheckConstraint("kind IN ('department', 'college')", name="ck_units_kind"),
        CheckConstraint(
            "source IN ('admin', 'simulation_snapshot')", name="ck_units_source"
        ),
        CheckConstraint("row_version >= 1", name="ck_units_row_version"),
        UniqueConstraint("code", name="uq_units_code"),
        UniqueConstraint("name", name="uq_units_name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    # 数据来源标记：课程模拟快照与管理员录入必须能区分，避免被当作实时真实清单。
    source: Mapped[str] = mapped_column(String(32), nullable=False, server_default="admin")
    # 行级乐观锁版本：编辑提交时带打开页面时的版本，不一致则拒绝覆盖。
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )


class Topic(Base, TimestampMixin):
    """咨询主题。主题与受理单位是两个维度，关联由管理员维护。"""

    __tablename__ = "topics"
    __table_args__ = (
        CheckConstraint("row_version >= 1", name="ck_topics_row_version"),
        UniqueConstraint("code", name="uq_topics_code"),
        UniqueConstraint("name", name="uq_topics_name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1", default=1
    )


class TopicUnit(Base, TimestampMixin):
    """主题与单位的关联（用于学生选择时给出可受理范围，由管理员维护）。"""

    __tablename__ = "topic_units"
    __table_args__ = (
        UniqueConstraint("topic_id", "unit_id", name="uq_topic_units_pair"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    topic_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("directory.topics.id", ondelete="CASCADE"), nullable=False
    )
    unit_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("directory.units.id", ondelete="CASCADE"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class CalendarRule(Base, TimestampMixin):
    """工作日历的例外项：默认周一至周五为工作日，周末为休息日。

    只登记与默认不同或有备注的日期（节假日、调休上班）。日期唯一。
    """

    __tablename__ = "calendar_rules"
    __table_args__ = (UniqueConstraint("date", name="uq_calendar_rules_date"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    is_workday: Mapped[bool] = mapped_column(Boolean, nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))


class DeadlineSetting(Base, TimestampMixin):
    """答复时限的工作日数设置（版本化，历史版本保留以便追溯）。"""

    __tablename__ = "deadline_settings"
    __table_args__ = (
        CheckConstraint("workdays BETWEEN 1 AND 30", name="ck_deadline_settings_workdays"),
        UniqueConstraint("version", name="uq_deadline_settings_version"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    workdays: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    effective_from: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(200))


class DirectoryAudit(Base):
    """目录管理动作的审计：谁、何时、为什么、改了什么（只存必要字段）。"""

    __tablename__ = "directory_audits"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('unit', 'topic', 'topic_unit', 'calendar', 'deadline')",
            name="ck_directory_audits_entity_type",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    before_value: Mapped[dict | None] = mapped_column(JSONB)
    after_value: Mapped[dict | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
