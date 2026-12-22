"""服务间内部调用：内部令牌依赖与多目标 HTTP 客户端。

内部接口只对集群内可达，网关不代理 ``/internal/*``。``InternalClient`` 统一超时与错误映射：
上游不可用映射为 503 ``SERVICE_UNAVAILABLE``（不允许用空数据冒充成功），
预期外的 4xx 视为内部配置错误。写调用不自动重试，避免重复副作用。
"""

import hmac
import logging
from collections.abc import Callable
from typing import Annotated, Any

import httpx
from fastapi import Header

from se_course_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

INTERNAL_TOKEN_HEADER = "X-Internal-Token"
MAX_IDS_PER_CALL = 200


def internal_token_dependency(expected_token_getter: Callable[[], str]):
    """校验 ``X-Internal-Token``（常量时间比较）。"""

    def dependency(
        x_internal_token: Annotated[str | None, Header(alias=INTERNAL_TOKEN_HEADER)] = None,
    ) -> None:
        expected = expected_token_getter()
        if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
            raise AppError(ErrorCode.INTERNAL_UNAUTHORIZED, "内部调用令牌无效")

    return dependency


class InternalClient:
    """指向某一个上游服务的同步客户端。"""

    def __init__(
        self,
        *,
        base_url: str,
        internal_token: str,
        timeout_seconds: float = 10.0,
        service_label: str = "上游服务",
    ) -> None:
        self._service_label = service_label
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            headers={INTERNAL_TOKEN_HEADER: internal_token},
        )

    def close(self) -> None:
        self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        params: dict | None = None,
        expected_status: tuple[int, ...] = (200,),
    ) -> Any:
        try:
            response = self._client.request(method, path, json=json, params=params)
        except httpx.HTTPError as exc:
            logger.warning("%s 调用 %s 失败：%s", self._service_label, path, exc.__class__.__name__)
            raise AppError(
                ErrorCode.SERVICE_UNAVAILABLE, f"{self._service_label}暂不可用，请稍后重试"
            ) from exc

        if response.status_code in expected_status:
            if response.status_code == 204 or not response.content:
                return None
            return response.json()
        if response.status_code >= 500:
            logger.warning("%s 调用 %s 返回 %s", self._service_label, path, response.status_code)
            raise AppError(
                ErrorCode.SERVICE_UNAVAILABLE, f"{self._service_label}暂不可用，请稍后重试"
            )
        logger.error("%s 调用 %s 被拒绝：%s", self._service_label, path, response.status_code)
        raise AppError(ErrorCode.INTERNAL_ERROR, "内部调用配置错误，请联系管理员")

    def get_json(self, path: str, *, params: dict | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post_json(
        self, path: str, payload: dict, *, expected_status: tuple[int, ...] = (200, 201)
    ) -> Any:
        return self.request("POST", path, json=payload, expected_status=expected_status)
