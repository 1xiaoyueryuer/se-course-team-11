"""网关应用：路由、`request_id` 透传、请求体大小限制与健康聚合。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from gateway.config import HOP_BY_HOP_HEADERS, UPSTREAM_NAMES, get_settings, resolve_domain
from se_course_common.errors import AppError, ErrorCode
from se_course_common.request_context import REQUEST_ID_HEADER, get_request_id
from se_course_common.web import create_service_app, error_response

logger = logging.getLogger(__name__)

SERVICE_NAME = "gateway"
VERSION = "0.1.0"

# 不带请求体的方法；其余方法按 max_request_bytes 限制大小。
BODYLESS_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# 上游响应中由本层重算或不应外传的首部。
STRIPPED_RESPONSE_HEADERS = HOP_BY_HOP_HEADERS | {"content-length", "content-encoding"}


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout_seconds, connect=5.0),
            follow_redirects=False,
        )
        try:
            yield
        finally:
            await app.state.client.aclose()
            app.state.client = None

    def probe_upstreams() -> None:
        """健康聚合：任一上游不可用即失败（不谎报健康）。"""

        unreachable: list[str] = []
        for name in UPSTREAM_NAMES:
            url = settings.upstreams[name].rstrip("/") + "/healthz"
            try:
                response = httpx.get(url, timeout=settings.health_timeout_seconds)
                if response.status_code != 200:
                    unreachable.append(f"{name}({response.status_code})")
            except httpx.HTTPError:
                unreachable.append(name)
        if unreachable:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "上游不可用：" + "、".join(unreachable))

    app = create_service_app(
        service_name=SERVICE_NAME,
        title="校园事务咨询与智能问答系统 API 网关",
        version=VERSION,
        cors_origins=settings.cors_origin_list,
        log_level=settings.log_level,
        lifespan=lifespan,
        health_checks=[("upstreams", probe_upstreams)],
    )
    app.state.client = None

    def pass_through(
        upstream_response: httpx.Response, stream, *, close_upstream: bool
    ) -> StreamingResponse:
        headers = {
            key: value
            for key, value in upstream_response.headers.items()
            if key.lower() not in STRIPPED_RESPONSE_HEADERS
        }
        headers[REQUEST_ID_HEADER] = get_request_id()
        return StreamingResponse(
            stream,
            status_code=upstream_response.status_code,
            headers=headers,
            media_type=upstream_response.headers.get("content-type"),
            background=BackgroundTask(upstream_response.aclose) if close_upstream else None,
        )

    @app.api_route(
        "/api/v1/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        tags=["代理"],
        summary="按域名前缀转发到对应业务服务",
    )
    async def proxy(rest: str, request: Request):
        path = f"/api/v1/{rest}"
        domain = resolve_domain(path)
        if domain is None:
            raise AppError(ErrorCode.NOT_FOUND, "接口不存在")

        body = b""
        if request.method not in BODYLESS_METHODS:
            body = await request.body()
            if len(body) > settings.max_request_bytes:
                raise AppError(
                    ErrorCode.PAYLOAD_TOO_LARGE,
                    f"请求体超过 {settings.max_request_mb} MB 限制",
                )

        url = settings.upstreams[domain].rstrip("/") + path
        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower() not in HOP_BY_HOP_HEADERS and key.lower() != "host"
        }
        headers[REQUEST_ID_HEADER] = get_request_id()
        headers["X-Forwarded-Proto"] = request.url.scheme
        if request.client is not None:
            headers["X-Forwarded-For"] = request.client.host

        client: httpx.AsyncClient | None = app.state.client
        if client is None:
            # 未经过 lifespan（例如直接构造应用的单测）时的兜底：一次性客户端。
            async with httpx.AsyncClient(
                timeout=settings.upstream_timeout_seconds, follow_redirects=False
            ) as temp:
                try:
                    response = await temp.request(
                        request.method,
                        url,
                        params=request.query_params,
                        content=body,
                        headers=headers,
                    )
                except httpx.HTTPError as exc:
                    logger.warning("上游 %s 调用失败：%s", domain, exc.__class__.__name__)
                    return error_response(
                        503, ErrorCode.SERVICE_UNAVAILABLE, "服务暂时不可用，请稍后重试"
                    )
                payload = await response.aread()
                return pass_through(response, iter([payload]), close_upstream=False)

        upstream_request = client.build_request(
            request.method,
            url,
            params=request.query_params,
            content=body,
            headers=headers,
        )
        try:
            upstream_response = await client.send(upstream_request, stream=True)
        except httpx.HTTPError as exc:
            logger.warning("上游 %s 调用失败：%s", domain, exc.__class__.__name__)
            return error_response(
                503, ErrorCode.SERVICE_UNAVAILABLE, "服务暂时不可用，请稍后重试"
            )
        return pass_through(
            upstream_response,
            upstream_response.aiter_raw(),
            close_upstream=True,
        )

    return app


app = create_app()
