"""身份服务的请求与响应契约（对外字段口径以此为准）。

口令、学号／工号与完整电话不进对外响应：本人或管理员查看账号详情时才有完整电话，
列表与其他响应只给 ``phone_masked``／``has_phone``；内部投影不含电话。
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

USERNAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{3,63}$"
PHONE_PATTERN = r"^[0-9+\- ]{6,20}$"
PASSWORD_MIN_LENGTH = 8
REASON_MIN_LENGTH = 4
REASONS = "管理动作必须写明原因（至少 4 个字符）"

Username = Annotated[
    str,
    Field(pattern=USERNAME_PATTERN, max_length=64, description="模拟账号用户名"),
]
Password = Annotated[str, Field(min_length=PASSWORD_MIN_LENGTH, max_length=128)]
Reason = Annotated[str, Field(min_length=REASON_MIN_LENGTH, max_length=200, description=REASONS)]
Phone = Annotated[str, Field(pattern=PHONE_PATTERN, max_length=20, description="预留电话（受限字段）")]
DisplayName = Annotated[str, Field(min_length=1, max_length=64)]
StudentNo = Annotated[str, Field(min_length=1, max_length=32)]
UnitCode = Annotated[str, Field(min_length=1, max_length=64)]
UnitName = Annotated[str, Field(min_length=1, max_length=128)]
IdentityCategory = Annotated[str, Field(min_length=1, max_length=32)]


class LoginRequest(BaseModel):
    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class RefreshRequest(BaseModel):
    refresh_token: Annotated[str, Field(min_length=16, max_length=128)]


class LogoutRequest(RefreshRequest):
    pass


class ProfileUpdateRequest(BaseModel):
    """学生在个人中心可修改的本人资料：当前仅身份类别（限三类）。"""

    model_config = ConfigDict(extra="forbid")

    identity_category: Literal["本科生", "硕士研究生", "博士研究生"]


Role = Literal["student", "staff", "admin"]


class HandoffCreateRequest(BaseModel):
    """统一门户声明要进入的工作台角色，服务端必须与当前用户角色一致。"""

    target_role: Role


class HandoffExchangeRequest(BaseModel):
    code: Annotated[str, Field(min_length=20, max_length=128)]
    target_role: Role


class HandoffOut(BaseModel):
    code: str
    expires_in: int


class ReasonRequest(BaseModel):
    reason: Reason


class PasswordResetRequest(BaseModel):
    password: Password
    reason: Reason


class UserCreateRequest(BaseModel):
    username: Username
    password: Password
    display_name: DisplayName
    role: Annotated[str, Field(pattern=r"^(student|staff|admin)$")]
    student_no: StudentNo | None = None
    identity_category: IdentityCategory | None = None
    unit_id: Annotated[int, Field(gt=0)] | None = None
    unit_code: UnitCode | None = None
    unit_name: UnitName | None = None
    phone: Phone | None = None
    reason: Reason


class UserUpdateRequest(BaseModel):
    """只更新显式提供的字段；``null`` 表示清空该字段。"""

    display_name: DisplayName | None = None
    student_no: StudentNo | None = None
    identity_category: IdentityCategory | None = None
    unit_id: Annotated[int, Field(gt=0)] | None = None
    unit_code: UnitCode | None = None
    unit_name: UnitName | None = None
    phone: Phone | None = None
    reason: Reason


class SelfUserOut(BaseModel):
    """本人视图：本人可看自己的预留电话。"""

    user_id: int
    username: str
    display_name: str
    role: str
    student_no: str | None
    identity_category: str | None
    unit_id: int | None
    unit_code: str | None
    unit_name: str | None
    phone: str | None
    has_phone: bool
    is_active: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    user: SelfUserOut


class AdminUserOut(BaseModel):
    """管理员列表视图：不返回完整电话，只给遮挡值与是否存在。"""

    user_id: int
    username: str
    display_name: str
    role: str
    student_no: str | None
    identity_category: str | None
    unit_id: int | None
    unit_code: str | None
    unit_name: str | None
    phone_masked: str | None
    has_phone: bool
    is_active: bool
    token_version: int
    created_at: datetime
    updated_at: datetime


class AdminUserDetailOut(AdminUserOut):
    """管理员账号详情：按权限矩阵可看完整预留电话，不返回口令摘要。"""

    phone: str | None
    created_by: int | None
    updated_by: int | None


class UserAuditOut(BaseModel):
    audit_id: int
    actor_user_id: int | None
    target_user_id: int | None
    action: str
    reason: str
    before_value: dict | None
    after_value: dict | None
    request_id: str | None
    created_at: datetime


class ProjectionOut(BaseModel):
    """内部最小投影：供其他服务确认身份与角色，不含口令与电话。"""

    user_id: int
    role: str
    is_active: bool
    display_name: str
    student_no: str | None
    identity_category: str | None
    unit_id: int | None
    unit_code: str | None
    unit_name: str | None
    has_phone: bool


class ProjectionListOut(BaseModel):
    items: list[ProjectionOut]
    count: int


class PhoneOut(BaseModel):
    """预留电话（内部接口专用）：只在学生选择“带入电话”时由咨询读取一次并保存快照。"""

    user_id: int
    is_active: bool
    has_phone: bool
    phone: str | None
