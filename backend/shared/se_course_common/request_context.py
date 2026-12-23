"""``request_id`` 的请求级上下文。

网关与每个服务都读写 ``X-Request-Id``：上游缺失时生成，随后贯穿日志与错误体。
只依赖标准库的 ``ContextVar``，因此同步与异步处理函数都能取到同一个值。
"""

from contextvars import ContextVar
from uuid import uuid4

REQUEST_ID_HEADER = "X-Request-Id"

_request_id: ContextVar[str] = ContextVar("se_course_request_id", default="")


def new_request_id() -> str:
    """生成新的请求 ID（UUID4 十六进制，便于日志检索）。"""

    return uuid4().hex


def set_request_id(value: str) -> None:
    _request_id.set(value)


def get_request_id() -> str:
    return _request_id.get()
