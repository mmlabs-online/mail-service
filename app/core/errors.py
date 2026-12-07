"""Domain errors and the shared JSON error envelope (R7).

Services raise `AppError` subclasses; the handlers below turn them into
`{"error": {"code": ..., "message": ..., "details": ...}}` responses.
"""

import logging
import os
import traceback
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

# One value for every 503 that tells the caller to retry (compose, queue_full).
RETRY_AFTER_SECONDS = 30


class AppError(Exception):
    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "bad_request"

    def __init__(
        self, message: str, details: Any = None, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class UnprocessableError(AppError):
    """A well-formed request the data refuses; `details` = `[{"field", "reason"}]`, no values."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "unprocessable"


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "Too many requests",
            details={"retry_after": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


class QueueFullError(ServiceUnavailableError):
    code = "queue_full"

    def __init__(self) -> None:
        super().__init__("Mail queue is full", headers={"Retry-After": str(RETRY_AFTER_SECONDS)})


class SendingPausedError(ServiceUnavailableError):
    """Gmail refused for quota or login: sending is paused (spec §6.1, §7.1)."""

    code = "sending_paused"

    def __init__(self, reason: str, retry_after: int) -> None:
        super().__init__(
            "Sending is paused",
            details={"reason": reason},
            headers={"Retry-After": str(retry_after)},
        )


class IdempotencyConflictError(ConflictError):
    code = "idempotency_conflict"

    def __init__(self, message_id: str) -> None:
        super().__init__(
            "Idempotency-Key reused with a different body",
            details={"id": message_id},
            headers={"Cache-Control": "no-store"},
        )


class LengthRequiredError(AppError):
    status_code = status.HTTP_411_LENGTH_REQUIRED
    code = "length_required"

    def __init__(self, message: str) -> None:
        super().__init__(message, details=None)


class PayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "payload_too_large"

    def __init__(self, message: str) -> None:
        super().__init__(message, details=None)


class UnsupportedMediaTypeError(AppError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_media_type"

    def __init__(self, message: str) -> None:
        super().__init__(message, details=None)


class UnknownTypeError(UnprocessableError):
    code = "unknown_type"

    def __init__(self) -> None:
        super().__init__("Unknown mail type")


class InvalidDataError(UnprocessableError):
    code = "invalid_data"

    def __init__(self, details: list[dict[str, str]]) -> None:
        super().__init__("Invalid data", details=details)


class LinkNotAllowedError(UnprocessableError):
    code = "link_not_allowed"

    def __init__(self, details: list[dict[str, str]]) -> None:
        super().__init__("Link not allowed", details=details)


class TypeNotAllowedError(PermissionDeniedError):
    code = "type_not_allowed"

    def __init__(self) -> None:
        super().__init__("Type not allowed for this app")


class ErrorBody(BaseModel):
    """The error object of every non-2xx JSON response."""

    code: str = Field(
        description=(
            "Machine-readable code, e.g. validation_error, unprocessable, not_found,"
            " method_not_allowed, conflict, unauthorized, permission_denied, rate_limited,"
            " service_unavailable, internal_error, unknown_type, invalid_data, link_not_allowed,"
            " type_not_allowed, length_required, payload_too_large, unsupported_media_type,"
            " queue_full, sending_paused, idempotency_conflict."
        )
    )
    message: str
    details: Any = Field(
        description=(
            "Always present. A list for validation_error, unprocessable, invalid_data and"
            " link_not_allowed, an object for"
            " rate_limited and sending_paused, an object {id} (the message accepted under the key)"
            " for idempotency_conflict, otherwise null."
        )
    )


class ErrorEnvelope(BaseModel):
    """R7: `{"error": {"code", "message", "details"}}`."""

    error: ErrorBody


def _envelope(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover
        raise exc
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(exc.code, exc.message, exc.details),
        headers=exc.headers,
    )


def safe_loc(error_type: str, loc: Sequence[str | int]) -> tuple[str | int, ...]:
    """Error location that never carries a caller-chosen key name (R1, spaceM#94).

    For `extra_forbidden` the last `loc` segment is the unknown key itself, so it is dropped and
    the detail names the containing object. While D5 refuses dict/list/tuple fields, this is the
    only error type whose `loc` can hold a caller string. The request models' `data: dict[str, Any]`
    is safe too: `Any` values and JSON string keys raise no key-bearing errors.
    """
    if error_type == "extra_forbidden":
        return tuple(loc[:-1])
    return tuple(loc)


async def _validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    details: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[str | int, ...], str]] = set()
    for e in exc.errors():
        loc = safe_loc(e["type"], e["loc"])
        key = (e["type"], loc, e["msg"])
        if key not in seen:  # one entry per container, in first-seen order
            seen.add(key)
            details.append({"type": e["type"], "loc": list(loc), "msg": e["msg"]})
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_envelope(
            "validation_error",
            "Request validation failed",
            # Never echo submitted values (`input`, `ctx`): they may hold emails or data (R1).
            jsonable_encoder(details),
        ),
    )


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    411: "length_required",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


async def _http_exception_handler(_: Request, exc: Exception) -> Response:
    """Framework errors (unknown path, 405, ...) in the envelope; never echoes `exc.detail`."""
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover
        raise exc
    status_code = exc.status_code
    if status_code in {204, 304}:
        return Response(status_code=status_code, headers=exc.headers)
    try:
        message = HTTPStatus(status_code).phrase
    except ValueError:
        message = "HTTP error"
    return JSONResponse(
        status_code=status_code,
        content=_envelope(_HTTP_CODES.get(status_code, "http_error"), message, None),
        headers=exc.headers,
    )


INTERNAL_ERROR_MESSAGE = "Internal Server Error"


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(chain) < 8:
        seen.add(id(current))
        chain.append(current)
        if current.__cause__ is not None:
            current = current.__cause__
        elif not current.__suppress_context__:
            current = current.__context__
        else:
            current = None
    return chain


def _frames(exc: BaseException) -> str:
    """`file:line in function` only: no source text, locals or message (they may hold input)."""
    frames = traceback.extract_tb(exc.__traceback__)[-30:]
    return " | ".join(f"{os.path.basename(f.filename)}:{f.lineno} in {f.name}" for f in frames)


def _log_unhandled(scope: Scope, exc: Exception) -> None:
    """One line, never `str(exc)`, query string, headers or body (R1)."""
    logger.error(
        "unhandled_exception request_id=%s method=%s route=%s exc_type=%s chain=%s frames=%s",
        scope.get("state", {}).get("request_id", "-"),
        scope.get("method", "-"),
        getattr(scope.get("route"), "path_format", None) or "-",
        type(exc).__qualname__,
        "<".join(type(e).__qualname__ for e in _exception_chain(exc)),
        _frames(exc),
    )


class UnhandledErrorMiddleware:
    """Innermost middleware: an unexpected exception becomes the 500 envelope.

    Sits inside the request id so the 500 carries it. Catches `Exception` only
    (`CancelledError` passes); an error after the response started is re-raised.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def _send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, _send)
        except Exception as exc:
            _log_unhandled(scope, exc)
            if started:
                raise
            response = JSONResponse(
                status_code=500, content=_envelope("internal_error", INTERNAL_ERROR_MESSAGE)
            )
            await response(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
