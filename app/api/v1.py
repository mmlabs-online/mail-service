from fastapi import APIRouter

from app.core.config import Settings
from app.modules.messages.router import router as messages_router
from app.modules.preview.router import router as preview_router
from app.modules.status.router import router as status_router
from app.modules.types.router import router as types_router

# Positive allowlist: any future environment value does not mount preview by accident.
PREVIEW_ENVS = frozenset({"local", "test", "staging"})


def build_v1_router(settings: Settings) -> APIRouter:
    """Preview is absent (not a runtime 404) outside PREVIEW_ENVS, so OpenAPI omits it too."""
    router = APIRouter(prefix="/v1")
    router.include_router(types_router)
    router.include_router(messages_router)
    router.include_router(status_router)
    if settings.app_env in PREVIEW_ENVS:
        router.include_router(preview_router)
    return router
