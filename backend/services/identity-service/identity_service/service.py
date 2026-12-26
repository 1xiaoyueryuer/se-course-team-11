"""身份与权限的业务逻辑：登录、令牌轮换、账号维护与审计。

约定：
- 用户名大小写不敏感（服务层按 ``lower(username)`` 查重）；学号／工号唯一。
- 停用、改口令都会自增 ``users.token_version`` 并作废该用户全部刷新令牌，旧访问令牌随
  网关／服务端的版本校验失效。
- 审计只写安全字段：不含口令摘要，电话只写遮挡值。
"""

import hashlib
import math
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.db import SCHEMA
from identity_service.models import AuthHandoff, LoginGuard, RefreshToken, User, UserAudit
from identity_service.schemas import (
    AdminUserDetailOut,
    AdminUserOut,
    PhoneOut,
    ProfileUpdateRequest,
    ProjectionOut,
    ProjectionListOut,
    SelfUserOut,
    UserCreateRequest,
    UserUpdateRequest,
)
from se_course_common.errors import AppError, ErrorCode
from se_course_common.pagination import PageParams, build_page
from se_course_common.privacy import mask_phone
from se_course_common.request_context import get_request_id
from se_course_common.security import (
    CurrentUser,
    create_access_token,
    hash_password,
    verify_password,
)

REFRESH_TOKEN_BYTES = 32
HANDOFF_CODE_BYTES = 32
HANDOFF_TTL_SECONDS = 60
AUDIT_CREATE = "create_user"
AUDIT_UPDATE = "update_user"
AUDIT_ENABLE = "enable_user"
AUDIT_DISABLE = "disable_user"
AUDIT_RESET_PASSWORD = "reset_password"
AUDIT_UPDATE_PROFILE = "update_profile"
# 审计记录的前后值只包含这些安全字段（电话另按遮挡值写入）。
AUDIT_FIELDS = (
    "display_name",
    "role",
    "student_no",
    "identity_category",
    "unit_id",
    "unit_code",
    "unit_name",
    "is_active",
    "token_version",
)


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    access_expires_in: int
    refresh_expires_in: int


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hash_handoff(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def safe_snapshot(user: User) -> dict:
    """审计用快照：安全字段＋遮挡后的电话，不含口令摘要。"""

    snapshot = {name: getattr(user, name) for name in AUDIT_FIELDS}
    snapshot["phone_masked"] = mask_phone(user.phone)
    snapshot["has_phone"] = bool(user.phone)
    return snapshot


def self_view(user: User) -> SelfUserOut:
    return SelfUserOut(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        student_no=user.student_no,
        identity_category=user.identity_category,
        unit_id=user.unit_id,
        unit_code=user.unit_code,
        unit_name=user.unit_name,
        phone=user.phone,
        has_phone=bool(user.phone),
        is_active=user.is_active,
    )


def admin_view(user: User) -> AdminUserOut:
    return AdminUserOut(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        student_no=user.student_no,
        identity_category=user.identity_category,
        unit_id=user.unit_id,
        unit_code=user.unit_code,
        unit_name=user.unit_name,
        phone_masked=mask_phone(user.phone),
        has_phone=bool(user.phone),
        is_active=user.is_active,
        token_version=user.token_version,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def admin_detail_view(user: User) -> AdminUserDetailOut:
    return AdminUserDetailOut(
        **admin_view(user).model_dump(),
        phone=user.phone,
        created_by=user.created_by,
        updated_by=user.updated_by,
    )


def projection_view(user: User) -> ProjectionOut:
    return ProjectionOut(
        user_id=user.id,
        role=user.role,
        is_active=user.is_active,
        display_name=user.display_name,
        student_no=user.student_no,
        identity_category=user.identity_category,
        unit_id=user.unit_id,
        unit_code=user.unit_code,
        unit_name=user.unit_name,
        has_phone=bool(user.phone),
    )


def _find_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise AppError(ErrorCode.NOT_FOUND, "账号不存在")
    return user


def find_by_username(session: Session, username: str) -> User | None:
    return session.execute(
        select(User).where(func.lower(User.username) == username.strip().lower())
    ).scalar_one_or_none()


def _ensure_username_free(session: Session, username: str, *, exclude_id: int | None = None) -> None:
    existing = find_by_username(session, username)
    if existing is not None and existing.id != exclude_id:
        raise AppError(
            ErrorCode.CONFLICT,
            "该用户名已存在",
            field_errors={"username": "该用户名已存在"},
        )


def _ensure_student_no_free(
    session: Session, student_no: str | None, *, exclude_id: int | None = None
) -> None:
    if student_no is None:
        return
    existing = session.execute(
        select(User).where(User.student_no == student_no)
    ).scalar_one_or_none()
    if existing is not None and existing.id != exclude_id:
        raise AppError(
            ErrorCode.CONFLICT,
            "该学号／工号已存在",
            field_errors={"student_no": "该学号／工号已存在"},
        )


def _write_audit(
    session: Session,
    *,
    actor_id: int | None,
    target_id: int | None,
    action: str,
    reason: str,
    before: dict | None,
    after: dict | None,
) -> None:
    session.add(
        UserAudit(
            actor_user_id=actor_id,
            target_user_id=target_id,
            action=action,
            reason=reason,
            before_value=before,
            after_value=after,
            request_id=get_request_id() or None,
        )
    )


def _login_guard(session: Session, *, username_key: str, now: datetime) -> LoginGuard:
    """获取或创建登录失败记录并加行锁；未知用户名同样记录，避免枚举账号。"""

    session.execute(
        pg_insert(LoginGuard)
        .values(
            username_key=username_key,
            failed_count=0,
            first_failed_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["username_key"])
    )
    guard = session.scalars(
        select(LoginGuard)
        .where(LoginGuard.username_key == username_key)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    return guard


def authenticate(session: Session, *, username: str, password: str) -> User:
    settings = get_settings()
    now = _now()
    username_key = username.strip().lower()[:64]
    guard = _login_guard(session, username_key=username_key, now=now)
    if guard.locked_until is not None and guard.locked_until > now:
        retry_after = max(1, math.ceil((guard.locked_until - now).total_seconds()))
        raise AppError(
            ErrorCode.RATE_LIMITED,
            "登录失败次数过多，请稍后重试",
            headers={"Retry-After": str(retry_after)},
        )
    if guard.locked_until is not None and guard.locked_until <= now:
        guard.locked_until = None
        guard.failed_count = 0
        guard.first_failed_at = now
    if (
        now - guard.first_failed_at
    ).total_seconds() > settings.login_failure_window_seconds:
        guard.failed_count = 0
        guard.first_failed_at = now

    user = find_by_username(session, username)
    if user is None or not verify_password(password, user.password_hash):
        guard.failed_count += 1
        guard.updated_at = now
        if guard.failed_count >= settings.login_max_failures:
            guard.locked_until = now + timedelta(seconds=settings.login_lock_seconds)
            # 登录失败需要通过异常返回；先提交失败计数／锁定记录，避免被请求级回滚吞掉。
            session.commit()
            raise AppError(
                ErrorCode.RATE_LIMITED,
                "登录失败次数过多，请稍后重试",
                headers={"Retry-After": str(settings.login_lock_seconds)},
            )
        session.commit()
        raise AppError(ErrorCode.INVALID_CREDENTIALS)
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED)
    # 登录成功清除该用户名的失败记录。
    session.delete(guard)
    return user


def revoke_user_refresh_tokens(session: Session, *, user_id: int) -> int:
    rows = session.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
    ).scalars().all()
    now = _now()
    for row in rows:
        row.revoked_at = now
    return len(rows)


def issue_tokens(
    session: Session,
    *,
    user: User,
    user_agent: str | None = None,
    rotated_from: int | None = None,
) -> IssuedTokens:
    settings = get_settings()
    access_ttl_minutes = settings.jwt_ttl_minutes
    refresh_ttl_days = settings.refresh_ttl_days
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        unit_id=user.unit_id,
        token_version=user.token_version,
        secret=settings.jwt_secret,
        ttl_minutes=access_ttl_minutes,
    )
    refresh_token = secrets.token_urlsafe(REFRESH_TOKEN_BYTES)
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=_hash_refresh(refresh_token),
            token_version=user.token_version,
            expires_at=_now() + timedelta(days=refresh_ttl_days),
            rotated_from=rotated_from,
            user_agent=(user_agent or "")[:128] or None,
        )
    )
    return IssuedTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        access_expires_in=access_ttl_minutes * 60,
        refresh_expires_in=refresh_ttl_days * 24 * 3600,
    )


def rotate_refresh_token(
    session: Session, *, refresh_token: str, user_agent: str | None = None
) -> tuple[User, IssuedTokens]:
    row = session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == _hash_refresh(refresh_token))
    ).scalar_one_or_none()
    if row is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    if row.revoked_at is not None:
        # 已轮换或已注销的刷新令牌被再次使用：视为凭据泄露，作废该用户全部会话。
        revoke_user_refresh_tokens(session, user_id=row.user_id)
        user = session.get(User, row.user_id)
        if user is not None:
            user.token_version += 1
        session.commit()
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    if row.expires_at <= _now():
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    user = _find_user(session, row.user_id)
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED)
    if row.token_version != user.token_version:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    row.revoked_at = _now()
    return user, issue_tokens(
        session, user=user, user_agent=user_agent, rotated_from=row.id
    )


def logout(session: Session, *, refresh_token: str) -> None:
    row = session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == _hash_refresh(refresh_token))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    row.revoked_at = _now()


def create_handoff(
    session: Session,
    *,
    user: User,
    target_role: str,
    user_agent: str | None = None,
) -> tuple[str, int]:
    """创建只能兑换一次的短时授权码，不把访问令牌交给浏览器地址栏。"""

    if user.role != target_role:
        raise AppError(ErrorCode.FORBIDDEN_ROLE)
    code = secrets.token_urlsafe(HANDOFF_CODE_BYTES)
    now = _now()
    session.execute(delete(AuthHandoff).where(AuthHandoff.expires_at <= now))
    session.add(
        AuthHandoff(
            user_id=user.id,
            code_hash=_hash_handoff(code),
            role=user.role,
            expires_at=now + timedelta(seconds=HANDOFF_TTL_SECONDS),
            user_agent=(user_agent or "")[:128] or None,
        )
    )
    return code, HANDOFF_TTL_SECONDS


def exchange_handoff(
    session: Session,
    *,
    code: str,
    target_role: str,
    user_agent: str | None = None,
) -> tuple[User, IssuedTokens]:
    """原子消费授权码并为目标工作台签发新的令牌。"""

    row = session.execute(
        select(AuthHandoff)
        .where(AuthHandoff.code_hash == _hash_handoff(code))
        .with_for_update()
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= _now():
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录跳转已失效，请重新登录")
    if row.role != target_role:
        raise AppError(ErrorCode.FORBIDDEN_ROLE)
    user = _find_user(session, row.user_id)
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED)
    if user.role != row.role:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录跳转已失效，请重新登录")
    row.used_at = _now()
    row.user_agent = (user_agent or row.user_agent or "")[:128] or None
    return user, issue_tokens(session, user=user, user_agent=user_agent)


def insert_user(
    session: Session,
    *,
    username: str,
    password: str,
    display_name: str,
    role: str,
    reason: str,
    actor_id: int | None = None,
    student_no: str | None = None,
    identity_category: str | None = None,
    unit_id: int | None = None,
    unit_code: str | None = None,
    unit_name: str | None = None,
    phone: str | None = None,
) -> User:
    """创建账号并写审计；管理员接口与种子脚本共用这一条路径。"""

    _ensure_username_free(session, username)
    _ensure_student_no_free(session, student_no)
    user = User(
        username=username.strip(),
        password_hash=hash_password(password),
        display_name=display_name.strip(),
        role=role,
        student_no=student_no,
        identity_category=identity_category,
        unit_id=unit_id,
        unit_code=unit_code,
        unit_name=unit_name,
        phone=phone,
        is_active=True,
        token_version=1,
        created_by=actor_id,
        updated_by=actor_id,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(ErrorCode.CONFLICT, "用户名或学号／工号已存在") from exc
    _write_audit(
        session,
        actor_id=actor_id,
        target_id=user.id,
        action=AUDIT_CREATE,
        reason=reason,
        before=None,
        after=safe_snapshot(user),
    )
    session.flush()
    session.refresh(user)
    return user


def create_user(
    session: Session, *, actor_id: int, payload: UserCreateRequest
) -> User:
    return insert_user(
        session,
        username=payload.username,
        password=payload.password,
        display_name=payload.display_name,
        role=payload.role,
        reason=payload.reason,
        actor_id=actor_id,
        student_no=payload.student_no,
        identity_category=payload.identity_category,
        unit_id=payload.unit_id,
        unit_code=payload.unit_code,
        unit_name=payload.unit_name,
        phone=payload.phone,
    )


def update_user(
    session: Session,
    *,
    actor_id: int,
    user_id: int,
    payload: UserUpdateRequest,
) -> User:
    user = _find_user(session, user_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    if not changes:
        raise AppError(ErrorCode.VALIDATION_FAILED, "没有需要更新的字段")
    if "student_no" in changes:
        _ensure_student_no_free(session, changes["student_no"], exclude_id=user.id)
    before = safe_snapshot(user)
    for field, value in changes.items():
        if isinstance(value, str):
            value = value.strip()
        setattr(user, field, value)
    user.updated_by = actor_id
    _write_audit(
        session,
        actor_id=actor_id,
        target_id=user.id,
        action=AUDIT_UPDATE,
        reason=payload.reason,
        before=before,
        after=safe_snapshot(user),
    )
    session.flush()
    session.refresh(user)
    return user


def _active_admin_count(session: Session, *, exclude_id: int | None = None) -> int:
    query = select(func.count()).select_from(User).where(
        User.role == "admin", User.is_active.is_(True)
    )
    if exclude_id is not None:
        query = query.where(User.id != exclude_id)
    return int(session.execute(query).scalar_one())


def set_active(
    session: Session,
    *,
    actor_id: int,
    user_id: int,
    active: bool,
    reason: str,
) -> User:
    user = _find_user(session, user_id)
    if user.is_active == active:
        raise AppError(
            ErrorCode.CONFLICT,
            "账号已是启用状态" if active else "账号已是停用状态",
        )
    if not active:
        if user.id == actor_id:
            raise AppError(ErrorCode.FORBIDDEN, "不能停用当前登录的管理员账号")
        if user.role == "admin" and _active_admin_count(session, exclude_id=user.id) == 0:
            raise AppError(ErrorCode.CONFLICT, "至少要保留一个启用的学校管理员账号")
    before = safe_snapshot(user)
    user.is_active = active
    user.updated_by = actor_id
    if not active:
        user.token_version += 1
        revoke_user_refresh_tokens(session, user_id=user.id)
    _write_audit(
        session,
        actor_id=actor_id,
        target_id=user.id,
        action=AUDIT_ENABLE if active else AUDIT_DISABLE,
        reason=reason,
        before=before,
        after=safe_snapshot(user),
    )
    session.flush()
    session.refresh(user)
    return user


def reset_password(
    session: Session, *, actor_id: int, user_id: int, password: str, reason: str
) -> User:
    user = _find_user(session, user_id)
    before = safe_snapshot(user)
    user.password_hash = hash_password(password)
    user.token_version += 1
    user.updated_by = actor_id
    revoke_user_refresh_tokens(session, user_id=user.id)
    _write_audit(
        session,
        actor_id=actor_id,
        target_id=user.id,
        action=AUDIT_RESET_PASSWORD,
        reason=reason,
        before=before,
        after=safe_snapshot(user),
    )
    session.flush()
    session.refresh(user)
    return user


def get_user(session: Session, *, user_id: int) -> User:
    return _find_user(session, user_id)


def checked_current_user(session: Session, *, current: CurrentUser) -> User:
    """本服务自己的接口必须重新校验启停用与令牌版本，停用后旧令牌立即失效。

    其他服务只校验令牌签名与有效期（短 TTL），因此停用对其他服务是“很快失效”，
    这条限制写在 F01 代码实施方案的未验证／限制一节。
    """

    user = _find_user(session, current.id)
    if not user.is_active:
        raise AppError(ErrorCode.ACCOUNT_DISABLED)
    if user.token_version != current.token_version:
        raise AppError(ErrorCode.UNAUTHENTICATED, "登录状态已失效，请重新登录")
    return user


def update_self_profile(
    session: Session, *, current: CurrentUser, payload: ProfileUpdateRequest
) -> User:
    """学生在个人中心修改本人手机号；写审计，不改变令牌版本。"""

    user = checked_current_user(session, current=current)
    if user.role != "student":
        raise AppError(ErrorCode.FORBIDDEN_ROLE)
    new_phone = payload.phone.strip() if payload.phone is not None else None
    if user.phone != new_phone:
        before = safe_snapshot(user)
        user.phone = new_phone
        user.updated_by = user.id
        _write_audit(
            session,
            actor_id=user.id,
            target_id=user.id,
            action=AUDIT_UPDATE_PROFILE,
            reason="本人修改手机号" if new_phone else "本人清除手机号",
            before=before,
            after=safe_snapshot(user),
        )
        session.flush()
        session.refresh(user)
    return user


def list_users(
    session: Session,
    *,
    params: PageParams,
    role: str | None = None,
    is_active: bool | None = None,
    keyword: str | None = None,
) -> dict:
    conditions = []
    if role is not None:
        conditions.append(User.role == role)
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))
    if keyword:
        pattern = f"%{keyword.strip().lower()}%"
        conditions.append(
            func.lower(User.username).like(pattern)
            | func.lower(User.display_name).like(pattern)
            | func.lower(func.coalesce(User.student_no, "")).like(pattern)
        )
    total = int(
        session.execute(
            select(func.count()).select_from(User).where(*conditions)
        ).scalar_one()
    )
    rows = session.execute(
        select(User)
        .where(*conditions)
        .order_by(User.id)
        .offset(params.offset)
        .limit(params.limit)
    ).scalars().all()
    return build_page([admin_view(user) for user in rows], params, total)


def list_audits(session: Session, *, user_id: int, params: PageParams) -> dict:
    _find_user(session, user_id)
    total = int(
        session.execute(
            select(func.count()).select_from(UserAudit).where(UserAudit.target_user_id == user_id)
        ).scalar_one()
    )
    rows = session.execute(
        select(UserAudit)
        .where(UserAudit.target_user_id == user_id)
        .order_by(UserAudit.id.desc())
        .offset(params.offset)
        .limit(params.limit)
    ).scalars().all()
    items = [
        {
            "audit_id": row.id,
            "actor_user_id": row.actor_user_id,
            "target_user_id": row.target_user_id,
            "action": row.action,
            "reason": row.reason,
            "before_value": row.before_value,
            "after_value": row.after_value,
            "request_id": row.request_id,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return build_page(items, params, total)


def projection(session: Session, *, user_id: int) -> ProjectionOut:
    return projection_view(_find_user(session, user_id))


def active_admins(session: Session) -> ProjectionListOut:
    """通知收件人查询：只返回启用管理员的最小投影，不含电话与口令摘要。"""

    users = session.scalars(
        select(User)
        .where(User.role == "admin", User.is_active.is_(True))
        .order_by(User.id.asc())
    ).all()
    return ProjectionListOut(
        items=[projection_view(user) for user in users],
        count=len(users),
    )


def projections_by_ids(session: Session, *, user_ids: list[int]) -> ProjectionListOut:
    """按 ID 批量读取最小投影，供其他服务在列表页补齐姓名，避免逐条 N+1 调用。"""

    unique_ids = list(dict.fromkeys(user_ids))
    if not unique_ids:
        return ProjectionListOut(items=[], count=0)
    users = session.scalars(select(User).where(User.id.in_(unique_ids))).all()
    by_id = {user.id: user for user in users}
    items = [projection_view(by_id[user_id]) for user_id in unique_ids if user_id in by_id]
    return ProjectionListOut(items=items, count=len(items))


def phone_projection(session: Session, *, user_id: int) -> PhoneOut:
    """内部接口专用：返回预留电话本人值，仅供咨询在“带入电话”时保存快照。"""

    user = _find_user(session, user_id)
    return PhoneOut(
        user_id=user.id,
        is_active=user.is_active,
        has_phone=bool(user.phone),
        phone=user.phone,
    )
