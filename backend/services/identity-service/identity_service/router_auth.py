"""登录、刷新、注销与当前用户。"""

from typing import Annotated

from fastapi import APIRouter, Header, Response

from identity_service import service
from identity_service.deps import CurrentUserDep, SessionDep
from identity_service.schemas import (
    HandoffCreateRequest,
    HandoffExchangeRequest,
    HandoffOut,
    LoginRequest,
    LogoutRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    SelfUserOut,
    TokenOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])

UserAgent = Annotated[str | None, Header(alias="User-Agent")]


def _token_out(user, tokens: service.IssuedTokens) -> TokenOut:
    return TokenOut(
        access_token=tokens.access_token,
        token_type="bearer",
        expires_in=tokens.access_expires_in,
        refresh_token=tokens.refresh_token,
        refresh_expires_in=tokens.refresh_expires_in,
        user=service.self_view(user),
    )


@router.post("/login", response_model=TokenOut, summary="本地模拟账号登录")
def login(payload: LoginRequest, session: SessionDep, user_agent: UserAgent = None) -> TokenOut:
    """校验口令与启停用后签发访问令牌与刷新令牌；失败不创建任何会话。"""

    user = service.authenticate(session, username=payload.username, password=payload.password)
    tokens = service.issue_tokens(session, user=user, user_agent=user_agent)
    session.commit()
    return _token_out(user, tokens)


@router.post("/refresh", response_model=TokenOut, summary="刷新访问令牌")
def refresh(
    payload: RefreshRequest, session: SessionDep, user_agent: UserAgent = None
) -> TokenOut:
    """刷新令牌一次性使用：成功后旧令牌立即作废并签发新令牌。"""

    user, tokens = service.rotate_refresh_token(
        session, refresh_token=payload.refresh_token, user_agent=user_agent
    )
    session.commit()
    return _token_out(user, tokens)


@router.post("/logout", status_code=204, summary="注销当前会话")
def logout(payload: LogoutRequest, session: SessionDep) -> Response:
    """作废该刷新令牌；未知或已作废的令牌返回 401。"""

    service.logout(session, refresh_token=payload.refresh_token)
    session.commit()
    return Response(status_code=204)


@router.post("/handoff", response_model=HandoffOut, summary="创建统一登录跳转授权码")
def create_handoff(
    payload: HandoffCreateRequest,
    session: SessionDep,
    current: CurrentUserDep,
    user_agent: UserAgent = None,
) -> HandoffOut:
    """统一门户用当前登录态创建一次性短时授权码。"""

    user = service.checked_current_user(session, current=current)
    code, expires_in = service.create_handoff(
        session,
        user=user,
        target_role=payload.target_role,
        user_agent=user_agent,
    )
    session.commit()
    return HandoffOut(code=code, expires_in=expires_in)


@router.post(
    "/handoff/exchange",
    response_model=TokenOut,
    summary="兑换统一登录跳转授权码",
)
def exchange_handoff(
    payload: HandoffExchangeRequest,
    session: SessionDep,
    user_agent: UserAgent = None,
) -> TokenOut:
    """目标工作台只允许兑换匹配角色的授权码，成功后授权码立即失效。"""

    user, tokens = service.exchange_handoff(
        session,
        code=payload.code,
        target_role=payload.target_role,
        user_agent=user_agent,
    )
    session.commit()
    return _token_out(user, tokens)


@router.get("/me", response_model=SelfUserOut, summary="当前登录用户")
def me(session: SessionDep, current: CurrentUserDep) -> SelfUserOut:
    """返回本人最小资料；停用或令牌版本失效立即拒绝。"""

    user = service.checked_current_user(session, current=current)
    return service.self_view(user)


@router.patch("/me", response_model=SelfUserOut, summary="修改本人手机号")
def update_me(
    payload: ProfileUpdateRequest, session: SessionDep, current: CurrentUserDep
) -> SelfUserOut:
    """仅学生可改本人手机号；身份类别等资料只读；停用或令牌版本失效立即拒绝，写审计。"""

    user = service.update_self_profile(session, current=current, payload=payload)
    session.commit()
    return service.self_view(user)
