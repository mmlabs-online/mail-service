from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1 import build_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.request_id import RequestIdMiddleware
from app.delivery.dispatcher import SHUTDOWN_DRAIN_SECONDS, Dispatcher
from app.delivery.ids import msgid_domain
from app.delivery.status import StatusStore
from app.delivery.transports import Transport, build_transport
from app.modules.health.router import router as health_router
from app.registry import Registry, build_registry


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    dispatcher: Dispatcher = app.state.dispatcher
    dispatcher.start()
    try:
        yield
    finally:
        await dispatcher.aclose(SHUTDOWN_DRAIN_SECONDS)  # read at call time: tests patch it


def create_app(
    settings: Settings | None = None,
    registry: Registry | None = None,
    *,
    transport: Transport | None = None,
) -> FastAPI:
    """`transport` is the test seam. There is no `dispatcher=`: the allowlist always applies."""
    settings = settings or get_settings()
    # Built before the app so a bad transport config stops startup (fail fast).
    if transport is None:
        transport = build_transport(settings)
    status_store = StatusStore()
    dispatcher = Dispatcher(
        transport,
        status=status_store,
        msgid_domain=msgid_domain(settings.mail_from),
        allowlist=settings.recipient_allowlist,
    )
    docs = settings.docs_enabled  # off in production unless API_DOCS_ENABLED=true
    app = FastAPI(
        title="mmlabs mail-service",
        version=settings.app_version,
        docs_url="/docs" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        redoc_url=None,
        lifespan=_lifespan,
    )
    # Added first = innermost: the 500 envelope passes the request id middleware.
    app.add_middleware(UnhandledErrorMiddleware)
    # Added last = outermost: every response carries the id.
    app.add_middleware(RequestIdMiddleware)
    app.state.settings = settings
    app.state.status_store = status_store
    app.state.dispatcher = dispatcher
    app.state.registry = registry or build_registry()  # a bad type definition stops startup
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(build_v1_router(settings))
    return app


# Built at import so a bad production config fails at startup.
app = create_app()
