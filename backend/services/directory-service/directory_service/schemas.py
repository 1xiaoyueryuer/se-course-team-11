"""基础数据与目录服务的请求／响应契约。

对外只用 ``/api/v1``：列表统一 ``items/page/page_size/total``，写操作统一要求 ``reason``。
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CODE_PATTERN = r"^[a-z0-9][a-z0-9_-]{1,63}$"
REASON_MIN_LENGTH = 4

Code = Annotated[str, Field(pattern=CODE_PATTERN, max_length=64, description="稳定编码，小写")]
Name = Annotated[str, Field(min_length=1, max_length=128)]
Description = Annotated[str, Field(max_length=2000)]
Reason = Annotated[str, Field(min_length=REASON_MIN_LENGTH, max_length=200, description="管理动作原因")]
Note = Annotated[str, Field(max_length=200)]
SortOrder = Annotated[int, Field(ge=0, le=9999)]
Kind = Literal["department", "college"]


class ReasonRequest(BaseModel):
    """只带原因的写操作（启停用、恢复默认规则）。"""

    reason: Reason


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    kind: Kind
    description: str | None = None
    sort_order: int
    is_active: bool
    source: Literal["admin", "simulation_snapshot"] = "admin"
    row_version: int


class UnitCreateRequest(BaseModel):
    code: Code
    name: Name
    kind: Kind
    description: Description | None = None
    sort_order: SortOrder = 0
    reason: Reason


class UnitUpdateRequest(BaseModel):
    name: Name | None = None
    kind: Kind | None = None
    description: Description | None = None
    sort_order: SortOrder | None = None
    expected_version: int = Field(
        ge=1, description="打开编辑时的 row_version；不一致时返回 409，避免覆盖他人修改"
    )
    reason: Reason


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None = None
    sort_order: int
    is_active: bool
    row_version: int


class TopicCreateRequest(BaseModel):
    code: Code
    name: Name
    description: Description | None = None
    sort_order: SortOrder = 0
    reason: Reason


class TopicUpdateRequest(BaseModel):
    name: Name | None = None
    description: Description | None = None
    sort_order: SortOrder | None = None
    expected_version: int = Field(
        ge=1, description="打开编辑时的 row_version；不一致时返回 409，避免覆盖他人修改"
    )
    reason: Reason


class TopicUnitOut(BaseModel):
    id: int
    topic_id: int
    topic_name: str
    unit_id: int
    unit_name: str
    is_active: bool


class TopicUnitSetRequest(BaseModel):
    topic_id: int
    unit_id: int
    is_active: bool = True
    reason: Reason


class CalendarDayOut(BaseModel):
    date: date
    is_workday: bool
    note: str | None = None


class CalendarWindowOut(BaseModel):
    start: date
    end: date
    workday_count: int
    days: list[CalendarDayOut]


class CalendarSetRequest(BaseModel):
    is_workday: bool
    note: Note | None = None
    reason: Reason


class DeadlineSettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    workdays: int
    effective_from: date | None = None
    note: str | None = None
    updated_at: datetime


class DeadlineSettingsOut(BaseModel):
    current: DeadlineSettingOut
    history: list[DeadlineSettingOut]


class DeadlineUpdateRequest(BaseModel):
    workdays: Annotated[int, Field(ge=1, le=30, description="答复时限的工作日数，默认 3")]
    effective_from: date | None = None
    note: Note | None = None
    reason: Reason


class DirectoryAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: int | None = None
    entity_type: str
    entity_id: int
    action: str
    reason: str
    before_value: dict | None = None
    after_value: dict | None = None
    request_id: str | None = None
    created_at: datetime


class UnitProjectionOut(BaseModel):
    unit_id: int
    code: str
    name: str
    kind: Kind
    is_active: bool
    description: str | None = None
    source: Literal["admin", "simulation_snapshot"] = "admin"


class TopicProjectionOut(BaseModel):
    topic_id: int
    code: str
    name: str
    is_active: bool


class TopicUnitProjectionOut(BaseModel):
    topic_id: int
    unit_id: int
    associated: bool
    is_active: bool
