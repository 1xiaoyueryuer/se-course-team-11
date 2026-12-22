import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

STUDENT_NO_PATTERN = r"^[A-Za-z0-9]{4,20}$"
PHONE_PATTERN = r"^1[3-9]\d{9}$"


def _validate_password(password: str) -> str:
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValueError("密码必须同时包含字母和数字")
    if len(password.encode("utf-8")) > 72:
        raise ValueError("密码 UTF-8 编码后不能超过 72 字节")
    return password


class RegisterIn(BaseModel):
    student_no: str = Field(min_length=4, max_length=20, pattern=STUDENT_NO_PATTERN)
    phone: str = Field(pattern=PHONE_PATTERN)
    password: str = Field(min_length=8, max_length=64)
    display_name: str | None = Field(default=None, max_length=50)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_password(value)

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    unit_type: Literal["department", "college"]
    description: str | None = None


class UnitListOut(BaseModel):
    items: list[UnitOut]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Literal["student", "staff"]
    display_name: str | None = None
    phone: str | None = None
    unit: UnitOut | None = None


class SessionOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=64)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return _validate_password(value)


class MessageOut(BaseModel):
    message: str


# --- Internal service-to-service contracts (API-INT-01/02) ---


class BatchIdsIn(BaseModel):
    ids: Annotated[list[Annotated[int, Field(gt=0)]], Field(min_length=1, max_length=200)]


class UserRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str | None = None
    role: Literal["student", "staff"]
    unit_id: int | None = None
    is_active: bool
    phone: str | None = None


class UnitRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    unit_type: Literal["department", "college"]
    description: str | None = None
    is_active: bool


class UserBatchOut(BaseModel):
    items: list[UserRefOut]


class UnitBatchOut(BaseModel):
    items: list[UnitRefOut]
