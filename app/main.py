import asyncio
import copy
import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from app.api.v1 import build_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.idempotency import IdempotencyStore
from app.core.request_id import RequestIdMiddleware
from app.delivery.alerts import AlertClient, build_alert_client
from app.delivery.dispatcher import SHUTDOWN_DRAIN_SECONDS, Dispatcher
from app.delivery.ids import msgid_domain
from app.delivery.status import StatusStore
from app.delivery.transports import Transport, build_transport
from app.modules.health.router import router as health_router
from app.registry import Registry, build_registry

logger = logging.getLogger(__name__)

_HANDLER_NAME = "mail-service"


class _StdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to the `sys.stdout` of the moment, so a replaced stream is never stale."""

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stdout
        super().emit(record)


class _SafeFormatter(logging.Formatter):
    """Never prints a traceback or stack: they hold the recipient and the rendered mail (R1, D8).

    A record with `exc_info` gets only ` exc_type=<class>` appended.
    """

    def format(self, record: logging.LogRecord) -> str:
        r = copy.copy(record)  # the original record keeps its `exc_info` for other handlers
        exc = r.exc_info[1] if isinstance(r.exc_info, tuple) else None
        name = type(exc).__qualname__ if exc is not None else None
        r.exc_info = r.exc_text = r.stack_info = None
        text = super().format(r)
        return text if name is None else f"{text} exc_type={name}"


_BOT_PATH_RE = re.compile(r"/bot[^/\s]+/")


class _TokenRedactFilter(logging.Filter):
    """Rewrites `/bot<token>/` to `/bot***/`. Defence in depth: httpx logs the request URL at
    INFO, and the Zalo URL carries the bot token (R1).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a malformed log call must not raise into the caller
            record.msg, record.args = "log_format_error", ()
            return True
        if _BOT_PATH_RE.search(message):
            record.msg = _BOT_PATH_RE.sub("/bot***/", message)
            record.args = ()
        return True


def _configure_logging() -> None:
    """INFO lines of `app.*` go to stdout. Idempotent (looked up by handler name).

    `propagate` stays on, so a future root handler (e.g. uvicorn `--log-config`) prints twice.
    `httpx` and `httpcore` are held at WARNING (their INFO line is the request URL) and carry
    the redaction filter too. No root handler is added.
    """
    for name in ("httpx", "httpcore"):
        lib = logging.getLogger(name)
        lib.setLevel(logging.WARNING)
        if not any(isinstance(f, _TokenRedactFilter) for f in lib.filters):
            lib.addFilter(_TokenRedactFilter())
    log = logging.getLogger("app")
    log.setLevel(logging.INFO)
    if any(h.get_name() == _HANDLER_NAME for h in log.handlers):
        return
    handler = _StdoutHandler()
    handler.set_name(_HANDLER_NAME)
    handler.setLevel(logging.INFO)
    handler.setFormatter(_SafeFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(_TokenRedactFilter())
    log.addHandler(handler)


def _asyncio_exception_handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """The default handler prints the exception message and traceback. Log the type only."""
    exc = context.get("exception")
    name = type(exc).__qualname__ if isinstance(exc, BaseException) else "-"
    logger.error("asyncio_error exc_type=%s", name)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    dispatcher: Dispatcher = app.state.dispatcher
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    loop.set_exception_handler(_asyncio_exception_handler)
    try:
        dispatcher.start()
        yield
    finally:
        try:
            await dispatcher.aclose(SHUTDOWN_DRAIN_SECONDS)  # read at call time: tests patch it
        finally:
            try:
                client: AlertClient | None = app.state.alert_client
                if client is not None:
                    await client.aclose()
            finally:
                loop.set_exception_handler(previous)


def create_app(
    settings: Settings | None = None,
    registry: Registry | None = None,
    *,
    transport: Transport | None = None,
    alert_client: AlertClient | None = None,
) -> FastAPI:
    """`transport` and `alert_client` are the test seams (the client defaults to Zalo, if set).

    There is no `dispatcher=`: the allowlist always applies.
    """
    _configure_logging()
    settings = settings or get_settings()
    # Built before the app so a bad transport config stops startup (fail fast).
    if transport is None:
        transport = build_transport(settings)
    if alert_client is None:
        alert_client = build_alert_client(settings)
    status_store = StatusStore()
    dispatcher = Dispatcher(
        transport,
        status=status_store,
        msgid_domain=msgid_domain(settings.mail_from),
        allowlist=settings.recipient_allowlist,
        alert=alert_client,
        app_env=settings.app_env,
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
    app.state.alert_client = alert_client
    app.state.idempotency = IdempotencyStore()
    app.state.registry = registry or build_registry()  # a bad type definition stops startup
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(build_v1_router(settings))
    return app


# Built at import so a bad production config fails at startup.
app = create_app()
