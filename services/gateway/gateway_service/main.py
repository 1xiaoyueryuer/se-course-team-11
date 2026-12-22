import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from gateway_service.config import Settings, get_settings
from gateway_service.proxy import GatewayMiddleware
from se_course_common.web import create_service_app

logger = logging.getLogger(__name__)

# Public prefixes owned by each internal service (longest match wins in the proxy).
ROUTE_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/api/v1/auth", "identity"),
    ("/api/v1/units", "identity"),
    ("/api/v1/staff/tickets", "consultation"),
    ("/api/v1/tickets", "consultation"),
    ("/api/v1/knowledge", "knowledge"),
)

_gateway_instances: list[GatewayMiddleware] = []


class TrackedGatewayMiddleware(GatewayMiddleware):
    """Keeps a reference to the running instance so the HTTP client can be closed."""

    def __init__(self, app, **kwargs) -> None:
        super().__init__(app, **kwargs)
        _gateway_instances.append(self)


def _upstreams(settings: Settings) -> dict[str, str]:
    return {
        "identity": settings.identity_base_url,
        "consultation": settings.consultation_base_url,
        "knowledge": settings.knowledge_base_url,
    }


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        for instance in _gateway_instances:
            await instance.aclose()
        _gateway_instances.clear()

    app = create_service_app(
        title="校园事务咨询 · API 网关",
        cors_origins=settings.cors_origins_list,
        lifespan=lifespan,
    )

    upstreams = _upstreams(settings)
    routes = [
        (prefix, upstreams[service_name]) for prefix, service_name in ROUTE_PREFIXES
    ]
    app.add_middleware(
        TrackedGatewayMiddleware,
        routes=routes,
        timeout_seconds=settings.upstream_timeout_seconds,
        max_request_bytes=settings.max_request_mb * 1024 * 1024,
        transport=transport,
    )
    # CORS must wrap the proxy: the gateway owns CORS for proxied responses too, so
    # no upstream access-control-* header ever reaches the browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> JSONResponse:
        results: dict[str, str] = {}
        async with httpx.AsyncClient(transport=transport, timeout=3.0) as client:
            for name, base_url in upstreams.items():
                try:
                    response = await client.get(f"{base_url.rstrip('/')}/healthz")
                except httpx.HTTPError:
                    results[name] = "unavailable"
                    continue
                results[name] = "ok" if response.status_code == 200 else "unavailable"
        healthy = all(value == "ok" for value in results.values())
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={
                "service": "gateway",
                "status": "ok" if healthy else "unavailable",
                "upstreams": results,
            },
        )

    return app


app = create_app()
