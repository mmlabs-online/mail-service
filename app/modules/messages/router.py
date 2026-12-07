import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request, Response

from app.api.body import MAX_BODY_BYTES, READ_TIMEOUT_S, inline_schema, read_json_body
from app.api.caller import Caller, get_caller
from app.core.config import Settings
from app.core.errors import (
    RETRY_AFTER_SECONDS,
    ErrorEnvelope,
    IdempotencyConflictError,
    InvalidDataError,
    NotFoundError,
    QueueFullError,
    SendingPausedError,
    ServiceUnavailableError,
)
from app.core.idempotency import IdempotencyConflict, IdempotencyStore, canonical_json
from app.delivery.dispatcher import (
    Dispatcher,
    DispatcherClosed,
    MessageTooLarge,
    QueueFull,
    SendingPaused,
)
from app.delivery.ids import new_message_id
from app.delivery.mail import OutboundMail
from app.delivery.status import StatusStore
from app.mail.types import Priority
from app.modules.messages.schemas import MessageAccepted, MessageRequest, MessageStatus
from app.registry import Registry
from app.render.compose import compose
from app.render.message import build_email

router = APIRouter(tags=["messages"])

_ID = re.compile(r"msg_[0-9a-f]{32}")


@router.post(
    "/messages",
    status_code=202,
    # The body is parsed by hand after authentication, so FastAPI cannot derive the schema.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": inline_schema(MessageRequest)}},
        }
    },
    responses={
        200: {"model": MessageAccepted, "description": "Replay: same key and body"},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        409: {
            "model": ErrorEnvelope,
            "description": (
                "idempotency_conflict: same key, different body;"
                " details.id is the message accepted under this key"
            ),
        },
        411: {"model": ErrorEnvelope},
        413: {"model": ErrorEnvelope},
        415: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        503: {
            "model": ErrorEnvelope,
            "description": "service_unavailable, queue_full or sending_paused (Retry-After set)",
        },
    },
)
async def send_message(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(get_caller)],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", pattern=r"^[\x21-\x7e]{1,128}$")
    ],
) -> MessageAccepted:
    """Queue one mail. `202` means queued, not delivered; the same key and body replays as `200`.

    Authentication, then the key header, then the bounded body (R2).
    """
    body = await read_json_body(
        request, MessageRequest, cap=MAX_BODY_BYTES, timeout_s=READ_TIMEOUT_S
    )
    # INVARIANT: no `await` below this line. Lookup, compose, submit and record run as one step
    # on the event loop, so two requests with the same key can never both send. Moving compose
    # or build_email to a thread needs a "pending" reservation in the store first.
    settings: Settings = request.app.state.settings
    registry: Registry = request.app.state.registry
    dispatcher: Dispatcher = request.app.state.dispatcher
    store: IdempotencyStore = request.app.state.idempotency
    response.headers["Cache-Control"] = "no-store"

    # Built from the request as received, not from a model dump (a field that a model excludes
    # from its dump must still count). `locale` counts too (Q58).
    try:
        canonical = canonical_json(
            {"type": body.type, "to": body.to, "locale": body.locale, "data": body.data}
        )
    except ValueError:  # NaN or Infinity in `data`; the text would not name the value anyway
        canonical = None
    if canonical is None:
        raise InvalidDataError([{"field": "data", "reason": "invalid_json_value"}])

    try:
        replay = store.get(caller.app_key, idempotency_key, canonical)
        conflict_id = None
    except IdempotencyConflict as exc:
        replay = None
        conflict_id = exc.message_id
    if conflict_id is not None:
        raise IdempotencyConflictError(conflict_id)
    if replay is not None:
        response.status_code = 200
        return MessageAccepted(id=replay[0], status="queued")

    rendered = compose(
        registry,
        caller_app=caller.app_key,
        type_name=body.type,
        data=body.data,
        origins=settings.mail_app_origins,
    )
    try:
        message = build_email(rendered, to=body.to)
    except ValueError:  # unreachable after `strict_recipient`; defence in depth
        message = None
    if message is None:
        raise InvalidDataError([{"field": "to", "reason": "invalid_recipient"}])

    # Type and app come from the registry entry, never from the request (log-injection guard).
    mail = OutboundMail(
        id=new_message_id(),
        type=rendered.type,
        app=rendered.app,
        priority="high" if rendered.priority is Priority.HIGH else "normal",
        to=body.to,
        message=message,
    )
    outcome = "ok"
    reason: Literal["quota", "auth"] = "quota"
    retry_after = RETRY_AFTER_SECONDS
    try:
        dispatcher.submit(mail)
    except SendingPaused as exc:  # before QueueFull: the two are unrelated
        outcome, reason, retry_after = "paused", exc.reason, exc.retry_after
    except DispatcherClosed:  # before QueueFull: it is a subclass
        outcome = "closed"
    except QueueFull:
        outcome = "full"
    except MessageTooLarge:
        outcome = "too_large"
    if outcome == "closed":
        del mail
        raise ServiceUnavailableError(
            "Service Unavailable", headers={"Retry-After": str(RETRY_AFTER_SECONDS)}
        )
    if outcome == "paused":  # the key is not stored: a retry after the pause is a fresh send
        del mail
        raise SendingPausedError(reason, retry_after)
    if outcome == "full":
        del mail
        raise QueueFullError
    if outcome == "too_large":
        del mail
        raise InvalidDataError([{"field": "data", "reason": "message_too_large"}])
    store.put(caller.app_key, idempotency_key, canonical, mail.id, "queued")
    return MessageAccepted(id=mail.id, status="queued")


@router.get(
    "/messages/{message_id}",
    responses={401: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}},
)
async def get_message(
    message_id: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(get_caller)],
) -> MessageStatus:
    """Status of one of the caller's own messages. Never the recipient or data (R1)."""
    store: StatusStore = request.app.state.status_store
    record = store.get(message_id) if _ID.fullmatch(message_id) else None
    # One statement for malformed, unknown, expired and another app's id: one 404 body.
    if record is None or record.app != caller.app_key:
        raise NotFoundError("Not Found")
    response.headers["Cache-Control"] = "no-store"
    return MessageStatus(
        id=record.id,
        type=record.type,
        status=record.status,
        attempts=record.attempts,
        last_error_kind=record.last_error_kind,
        created_at=record.created_at,
        sent_at=record.sent_at,
    )
