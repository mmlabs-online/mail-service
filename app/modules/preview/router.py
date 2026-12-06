from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.body import MAX_BODY_BYTES, READ_TIMEOUT_S, inline_schema, read_json_body
from app.api.caller import Caller, get_caller
from app.api.schemas import Locale, MailDataIn, TypeName
from app.core.config import Settings
from app.core.errors import ErrorEnvelope
from app.registry import Registry
from app.render.compose import compose

router = APIRouter(tags=["preview"])


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    type: TypeName
    data: MailDataIn
    locale: Locale | None = None  # reserved, v1 ignores it


class PreviewResponse(BaseModel):
    subject: str
    html: str
    text: str


@router.post(
    "/preview",
    # The body is parsed by hand after authentication, so FastAPI cannot derive the schema.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": inline_schema(PreviewRequest)}},
        }
    },
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        411: {"model": ErrorEnvelope},
        413: {"model": ErrorEnvelope},
        415: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
)
async def preview(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(get_caller)],
) -> PreviewResponse:
    """Render a mail without sending it. `caller_app` comes from the dependency only (R2).

    Authentication runs before the body is read or parsed (AC4).
    """
    body = await read_json_body(
        request, PreviewRequest, cap=MAX_BODY_BYTES, timeout_s=READ_TIMEOUT_S
    )
    settings: Settings = request.app.state.settings
    registry: Registry = request.app.state.registry
    rendered = compose(
        registry,
        caller_app=caller.app_key,
        type_name=body.type,
        data=body.data,
        origins=settings.mail_app_origins,
    )
    response.headers["Cache-Control"] = "no-store"
    return PreviewResponse(subject=rendered.subject, html=rendered.html, text=rendered.text)
