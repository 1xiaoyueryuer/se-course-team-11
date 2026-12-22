"""ASGI proxy middleware that forwards public API prefixes to internal services.

Design constraints (see docs/features/F06):
- The browser only ever talks to the gateway; internal services bind loopback only.
- CORS is owned by the gateway: ``Origin`` is not forwarded upstream and any
  ``access-control-*`` header an upstream emits is stripped, so the browser never
  sees duplicate CORS headers.
- Upstream connection problems become a 503 ``SERVICE_UNAVAILABLE`` envelope
  matching the shared error contract instead of a 500 stack trace.
- Bodies are buffered with a strict size cap (``MAX_REQUEST_MB``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Iterable

import httpx

logger = logging.getLogger(__name__)

HOP_BY_HOP_REQUEST_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "origin",
}
HOP_BY_HOP_RESPONSE_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}

ASGIApp = Callable[[dict, Callable[[], Awaitable[dict]], Callable[[dict], Awaitable[None]]], Awaitable[None]]


def _error_body(code: str, message: str) -> bytes:
    return json.dumps(
        {"error": {"code": code, "message": message, "details": {}}}, ensure_ascii=False
    ).encode("utf-8")


class GatewayMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        routes: Iterable[tuple[str, str]],
        timeout_seconds: float,
        max_request_bytes: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.app = app
        # Longest prefix first so /api/v1/staff/tickets wins over /api/v1/tickets.
        self.routes = sorted(routes, key=lambda item: len(item[0]), reverse=True)
        self.max_request_bytes = max_request_bytes
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
            follow_redirects=False,
        )

    def match(self, path: str) -> str | None:
        for prefix, base_url in self.routes:
            if path == prefix or path.startswith(prefix + "/"):
                return base_url.rstrip("/")
        return None

    async def __call__(self, scope: dict, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # CORS preflight is answered by the gateway's own CORSMiddleware.
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        target = self.match(scope.get("path", ""))
        if target is None:
            await self.app(scope, receive, send)
            return
        await self._proxy(scope, receive, send, target)

    async def _read_body(self, receive) -> bytes | None:
        """Return the request body, or None when it exceeds the cap."""
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return bytes(body)
            body.extend(message.get("body", b""))
            if len(body) > self.max_request_bytes:
                return None
            if not message.get("more_body", False):
                return bytes(body)

    async def _proxy(self, scope: dict, receive, send, base_url: str) -> None:
        body = await self._read_body(receive)
        if body is None:
            await self._send_envelope(
                send, 413, "PAYLOAD_TOO_LARGE", "请求体超过网关大小限制"
            )
            return

        path = scope.get("path", "")
        raw_query = scope.get("query_string", b"")
        url = base_url + path + (f"?{raw_query.decode('latin-1')}" if raw_query else "")

        headers = [
            (name.decode("latin-1"), value.decode("latin-1"))
            for name, value in scope.get("headers", [])
            if name.decode("latin-1").lower() not in HOP_BY_HOP_REQUEST_HEADERS
        ]
        client = scope.get("client")
        if client:
            forwarded_for = ""
            for name, value in headers:
                if name.lower() == "x-forwarded-for":
                    forwarded_for = f"{value}, "
                    break
            headers.append(("x-forwarded-for", f"{forwarded_for}{client[0]}"))

        try:
            response = await self.client.request(
                scope["method"], url, headers=headers, content=body
            )
        except httpx.TimeoutException:
            logger.warning("Gateway timeout forwarding %s %s", scope["method"], path)
            await self._send_envelope(
                send, 503, "SERVICE_UNAVAILABLE", "依赖服务响应超时，请稍后重试"
            )
            return
        except httpx.HTTPError:
            logger.warning("Gateway upstream failure forwarding %s %s", scope["method"], path)
            await self._send_envelope(
                send, 503, "SERVICE_UNAVAILABLE", "依赖服务暂不可用，请稍后重试"
            )
            return

        response_headers = [
            (name.encode("latin-1"), value.encode("latin-1"))
            for name, value in response.headers.multi_items()
            if name.lower() not in HOP_BY_HOP_RESPONSE_HEADERS
            and not name.lower().startswith("access-control-")
        ]
        response_headers.append(
            (b"content-length", str(len(response.content)).encode("ascii"))
        )
        await send(
            {
                "type": "http.response.start",
                "status": response.status_code,
                "headers": response_headers,
            }
        )
        await send({"type": "http.response.body", "body": response.content})

    async def _send_envelope(self, send, status_code: int, code: str, message: str) -> None:
        body = _error_body(code, message)
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def aclose(self) -> None:
        await self.client.aclose()
