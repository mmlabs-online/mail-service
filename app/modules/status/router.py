from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AwareDatetime, BaseModel

from app.api.caller import Caller, get_caller
from app.core.errors import RETRY_AFTER_SECONDS, ErrorEnvelope, ServiceUnavailableError
from app.delivery.dispatcher import Dispatcher

router = APIRouter(tags=["status"])


class StatusOut(BaseModel):
    """Spec §6.2. `reason` and `paused_until` are present only while paused."""

    sending: Literal["ok", "paused"]
    reason: Literal["quota", "auth"] | None = None
    paused_until: AwareDatetime | None = None


@router.get(
    "/status",
    response_model_exclude_none=True,
    responses={401: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
)
async def get_status(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(get_caller)],
) -> StatusOut:
    """Whether sending is paused (Gmail quota or login refusal). Any valid key."""
    del caller
    dispatcher: Dispatcher = request.app.state.dispatcher
    state = dispatcher.sending_state()
    if state.kind == "stopped":
        raise ServiceUnavailableError(
            "Service Unavailable",
            headers={"Retry-After": str(RETRY_AFTER_SECONDS), "Cache-Control": "no-store"},
        )
    response.headers["Cache-Control"] = "no-store"
    if state.kind == "paused":
        until = state.paused_until.replace(microsecond=0) if state.paused_until else None
        return StatusOut(sending="paused", reason=state.reason, paused_until=until)
    return StatusOut(sending="ok")
