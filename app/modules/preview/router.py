from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, ValidationError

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
            "content": {"application/json": {"schema": PreviewRequest.model_json_schema()}},
        }
    },
    responses={
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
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
    try:
        body = PreviewRequest.model_validate_json(await request.body())
    except ValidationError as exc:
        # Same envelope as FastAPI's own body errors; the handler keeps type/loc/msg only (R1).
        raise RequestValidationError(
            [
                {**e, "loc": ("body", *e["loc"])}
                for e in exc.errors(include_input=False, include_context=False, include_url=False)
            ]
        ) from None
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
