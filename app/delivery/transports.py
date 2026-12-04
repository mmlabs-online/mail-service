"""Transports behind one `Transport` protocol (spec §4, §11).

Nothing here logs an address, a subject, a body or SMTP reply text (R1), and SMTP debug output
is never enabled. Errors are mapped to `MailDeliveryError` outside the `except` block so no
reply text is chained.
"""

import asyncio
import logging
import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any, Protocol

from pydantic import SecretStr

from app.core.config import Settings
from app.delivery.errors import MailDeliveryError, classify_smtp_error
from app.delivery.mail import OutboundMail

logger = logging.getLogger(__name__)

SENDER_NAME = "mmlabs"
SMTP_TIMEOUT_SECONDS = 15.0
_LOCAL_FROM = "mail-service@localhost"

SmtpFactory = Callable[..., smtplib.SMTP]


class Transport(Protocol):
    async def send(self, mail: OutboundMail) -> None:
        """Deliver one message or raise `MailDeliveryError`."""
        ...


def _prepare_headers(mail: OutboundMail, from_address: str) -> None:
    """Idempotent: refuse Cc/Bcc, check or set `To`, set `From` only when absent (R2, R4)."""
    msg = mail.message
    ok = msg["Cc"] is None and msg["Bcc"] is None
    if ok and msg["To"] is None:
        msg["To"] = mail.to
    elif ok:
        addresses = msg["To"].addresses
        ok = len(addresses) == 1 and addresses[0].addr_spec.casefold() == mail.to.casefold()
    if not ok:
        raise MailDeliveryError("permanent")
    if msg["From"] is None:
        msg["From"] = formataddr((SENDER_NAME, from_address))


def _tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _smtp(factory: SmtpFactory | None, host: str, port: int, timeout: float) -> Any:
    return (factory or smtplib.SMTP)(host, port, timeout=timeout)  # resolved at call time


def _deliver(
    factory: SmtpFactory | None,
    host: str,
    port: int,
    timeout: float,
    setup: Callable[[Any], None],
    send: Callable[[Any], None],
) -> None:
    """Run one SMTP session. An error after `send` returned (e.g. on QUIT) is not a failure, so
    the retry loop never duplicates a delivered mail; a QUIT error never hides the real one."""
    error: MailDeliveryError | None = None
    delivered = False
    try:
        with _smtp(factory, host, port, timeout) as smtp:
            try:
                setup(smtp)
                send(smtp)
                delivered = True
            except Exception as exc:  # mapped below, outside the handler: no chained reply text
                error = classify_smtp_error(exc)
                raise
    except Exception as exc:
        if error is None and not delivered:
            error = classify_smtp_error(exc)
    if error is not None:
        raise error


class GmailSmtpTransport:
    """`smtp.gmail.com:587`, STARTTLS required, App Password login (stdlib `smtplib`)."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: SecretStr,
        from_address: str,
        timeout: float = SMTP_TIMEOUT_SECONDS,
        smtp_factory: SmtpFactory | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from = from_address
        self._timeout = timeout
        self._factory = smtp_factory

    async def send(self, mail: OutboundMail) -> None:
        _prepare_headers(mail, self._from)
        await asyncio.to_thread(self._send_sync, mail.message, mail.to)

    def _send_sync(self, msg: EmailMessage, to: str) -> None:
        def setup(smtp: Any) -> None:
            smtp.ehlo()
            smtp.starttls(context=_tls_context())
            smtp.ehlo()
            smtp.login(self._username, self._password.get_secret_value())

        def send(smtp: Any) -> None:
            smtp.send_message(msg, from_addr=self._from, to_addrs=[to])

        _deliver(self._factory, self._host, self._port, self._timeout, setup, send)


class MailpitTransport:
    """Plain SMTP to a local Mailpit: no TLS, no login. A separate class so Gmail keeps TLS."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        from_address: str,
        timeout: float = SMTP_TIMEOUT_SECONDS,
        smtp_factory: SmtpFactory | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._from = from_address
        self._timeout = timeout
        self._factory = smtp_factory

    async def send(self, mail: OutboundMail) -> None:
        _prepare_headers(mail, self._from)
        await asyncio.to_thread(self._send_sync, mail.message, mail.to)

    def _send_sync(self, msg: EmailMessage, to: str) -> None:
        def send(smtp: Any) -> None:
            smtp.send_message(msg, from_addr=self._from, to_addrs=[to])

        _deliver(
            self._factory, self._host, self._port, self._timeout, lambda smtp: smtp.ehlo(), send
        )


class ConsoleTransport:
    """Local: logs id and type only."""

    async def send(self, mail: OutboundMail) -> None:
        logger.info("mail_console id=%s type=%s", mail.id, mail.type)


def build_transport(settings: Settings) -> Transport:
    if settings.mail_transport == "console":
        return ConsoleTransport()
    if settings.mail_transport == "mailpit":
        return MailpitTransport(
            host=settings.mailpit_host,
            port=settings.mailpit_port,
            from_address=settings.mail_from or _LOCAL_FROM,
        )
    if (
        not settings.transport_configured
        or settings.smtp_username is None
        or settings.smtp_password is None
        or settings.mail_from is None
    ):
        raise ValueError(
            "SMTP_USERNAME, SMTP_PASSWORD and MAIL_FROM must be set for MAIL_TRANSPORT=gmail"
        )
    return GmailSmtpTransport(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username,
        password=settings.smtp_password,
        from_address=settings.mail_from,
    )
