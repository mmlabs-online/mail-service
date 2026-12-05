from fastapi import FastAPI

from app.api.v1 import build_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.request_id import RequestIdMiddleware
from app.modules.health.router import router as health_router
from app.registry import Registry, build_registry


def create_app(settings: Settings | None = None, registry: Registry | None = None) -> FastAPI:
    settings = settings or get_settings()
    docs = settings.docs_enabled  # off in production unless API_DOCS_ENABLED=true
    app = FastAPI(
        title="mmlabs mail-service",
        version=settings.app_version,
        docs_url="/docs" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        redoc_url=None,
    )
    # Added first = innermost: the 500 envelope passes the request id middleware.
    app.add_middleware(UnhandledErrorMiddleware)
    # Added last = outermost: every response carries the id.
    app.add_middleware(RequestIdMiddleware)
    app.state.settings = settings
    app.state.registry = registry or build_registry()  # a bad type definition stops startup
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(build_v1_router(settings))
    return app


# Built at import so a bad production config fails at startup.
app = create_app()
