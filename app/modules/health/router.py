from typing import Any

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.core.errors import ErrorEnvelope, ServiceUnavailableError
from app.delivery.dispatcher import Dispatcher

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live(request: Request) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    return {"status": "ok", "version": settings.app_version}


@router.get("/ready", responses={503: {"model": ErrorEnvelope}})
async def ready(request: Request) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    if not settings.transport_configured:
        raise ServiceUnavailableError("Service Unavailable")
    dispatcher: Dispatcher = request.app.state.dispatcher
    state = dispatcher.sending_state()
    if state.kind == "stopped":  # the worker is gone: a restart is the only cure
        raise ServiceUnavailableError("Service Unavailable")
    if state.kind == "paused":  # still serving and keeping the queue: no reason, no time
        return {"status": "degraded"}
    return {"status": "ok", "transport": "ok"}
