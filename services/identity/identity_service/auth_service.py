from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.models import User
from identity_service.schemas import LoginIn, RegisterIn, SessionOut, UserOut
from se_course_common.errors import AppError, ErrorCode
from se_course_common.security import (
    create_access_token,
    hash_password,
    verify_password,
)


def _constraint_name(exc: IntegrityError) -> str:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", "") or ""


def build_session(user: User) -> SessionOut:
    settings = get_settings()
    token = create_access_token(
        user_id=user.id,
        role=user.role,
        unit_id=user.unit_id,
        secret=settings.jwt_secret,
        ttl_minutes=settings.jwt_ttl_minutes,
    )
    return SessionOut(
        access_token=token,
        expires_in=settings.jwt_ttl_minutes * 60,
        user=UserOut.model_validate(user),
    )


def register_student(db: Session, payload: RegisterIn) -> SessionOut:
    settings = get_settings()
    user = User(
        role="student",
        username=payload.student_no,
        phone=payload.phone,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password, settings.bcrypt_rounds),
        unit_id=None,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        constraint = _constraint_name(exc)
        if constraint == "uq_users_username" or "username" in str(exc.orig):
            raise AppError(ErrorCode.USERNAME_TAKEN, "该学号已被注册") from exc
        if constraint == "uq_users_phone" or "phone" in str(exc.orig):
            raise AppError(ErrorCode.PHONE_TAKEN, "该手机号已被使用") from exc
        raise
    db.refresh(user)
    return build_session(user)


def login(db: Session, payload: LoginIn) -> SessionOut:
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(ErrorCode.INVALID_CREDENTIALS, "账号或密码错误")
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED, "账号已被停用")
    return build_session(user)


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    settings = get_settings()
    if not verify_password(current_password, user.password_hash):
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            "当前密码不正确",
            {"current_password": "当前密码不正确"},
        )
    user.password_hash = hash_password(new_password, settings.bcrypt_rounds)
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
