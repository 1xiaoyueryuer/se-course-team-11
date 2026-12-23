"""写接口的统一返回：幂等键记录 + 直接返回业务响应体。

各路由只调用 :func:`write_json`，不各自实现幂等逻辑，保证“同一用户＋同一键重复提交只返回首次结果”
在所有咨询写动作上一致。
"""

from typing import Any, Callable

from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from consultation_service.db import SCHEMA
from se_course_common.idempotency import run_idempotent_write


def write_json(
    *,
    session: Session,
    scope: str,
    actor_id: int,
    key: str | None,
    payload: Any,
    action: Callable[[], dict],
    status_code: int = 200,
) -> JSONResponse:
    code, body = run_idempotent_write(
        session=session,
        schema=SCHEMA,
        scope=scope,
        user_id=actor_id,
        key=key,
        payload=payload.model_dump(),
        action=action,
        status_code=status_code,
    )
    return JSONResponse(status_code=code, content=body)
