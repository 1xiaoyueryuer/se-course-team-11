"""服务间内部调用：内部令牌依赖与多目标 HTTP 客户端。

内部接口只对集群内可达，网关不代理 ``/internal/*``。``InternalClient`` 统一超时与错误映射：
上游不可用映射为 503 ``SERVICE_UNAVAILABLE``（不允许用空数据冒充成功），
预期外的 4xx 视为内部配置错误。写调用不自动重试，避免重复副作用。

``base_url`` 可配置逗号分隔的多个端点；客户端轮询选择端点并在连续失败后熔断，
冷却后以半开探测恢复（轻量服务发现与负载均衡，不引入额外注册中心）。
"""

import hmac
import logging
from collections.abc import Callable
from typing import Annotated, Any

import httpx
from fastapi import Header

from se_course_common.errors import AppError, ErrorCode
from se_course_common.request_context import REQUEST_ID_HEADER, get_request_id
from se_course_common.resilience import EndpointPool, parse_base_urls
from se_course_common.tracing import TRACEPARENT_HEADER, outbound_span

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
    """指向一个或多个上游端点的同步客户端。"""

    def __init__(
        self,
        *,
        base_url: str,
        internal_token: str,
        timeout_seconds: float = 10.0,
        service_label: str = "上游服务",
        failure_threshold: int = 5,
        recovery_seconds: float = 30.0,
    ) -> None:
        self._service_label = service_label
        self._pool = EndpointPool(
            parse_base_urls(base_url),
            failure_threshold=failure_threshold,
            recovery_seconds=recovery_seconds,
        )
        self._internal_token = internal_token
        self._client = httpx.Client(
            timeout=timeout_seconds,
            headers={INTERNAL_TOKEN_HEADER: internal_token},
            trust_env=False,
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
        selected = self._pool.next()
        if selected is None:
            logger.warning("%s 全部端点处于熔断状态：%s", self._service_label, path)
            raise AppError(
                ErrorCode.SERVICE_UNAVAILABLE, f"{self._service_label}暂不可用，请稍后重试"
            )
        endpoint, breaker = selected
        url = endpoint + (path if path.startswith("/") else f"/{path}")
        with outbound_span(
            f"{method} {path}",
            {"http.request.method": method, "server.address": endpoint},
        ) as (span_context, span_result):
            headers = {TRACEPARENT_HEADER: span_context.traceparent()}
            request_id = get_request_id()
            if request_id:
                headers[REQUEST_ID_HEADER] = request_id
            try:
                response = self._client.request(
                    method, url, json=json, params=params, headers=headers
                )
            except httpx.HTTPError as exc:
                span_result["error"] = True
                breaker.record_failure()
                logger.warning(
                    "%s 调用 %s 失败：%s", self._service_label, path, exc.__class__.__name__
                )
                raise AppError(
                    ErrorCode.SERVICE_UNAVAILABLE, f"{self._service_label}暂不可用，请稍后重试"
                ) from exc
            span_result["status_code"] = response.status_code

            if response.status_code >= 500:
                breaker.record_failure()
            else:
                # 4xx 说明端点可达，属于调用契约问题，不触发熔断。
                breaker.record_success()

            if response.status_code in expected_status:
                if response.status_code == 204 or not response.content:
                    return None
                return response.json()
            if response.status_code >= 500:
                logger.warning(
                    "%s 调用 %s 返回 %s", self._service_label, path, response.status_code
                )
                raise AppError(
                    ErrorCode.SERVICE_UNAVAILABLE, f"{self._service_label}暂不可用，请稍后重试"
                )
            logger.error(
                "%s 调用 %s 被拒绝：%s", self._service_label, path, response.status_code
            )
            raise AppError(ErrorCode.INTERNAL_ERROR, "内部调用配置错误，请联系管理员")

    def get_json(self, path: str, *, params: dict | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post_json(
        self, path: str, payload: dict, *, expected_status: tuple[int, ...] = (200, 201)
    ) -> Any:
        return self.request("POST", path, json=payload, expected_status=expected_status)
