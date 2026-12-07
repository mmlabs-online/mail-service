"""Admin alert seam (spec §7.3, M12).

R1: an `Alert` holds enums and a datetime only, so no mail content can reach it, and its text
comes from fixed templates. The text is sent to the channel and never logged.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

import httpx
from pydantic import SecretStr

from app.core.config import Settings

# Zalo Bot API host and path. UNVERIFIED (Q73): confirm against the official docs before P5 (M-3).
ZALO_API_HOST = "bot-api.zaloplatforms.com"
ZALO_SEND_PATH = "/bot{token}/sendMessage"

ICT = timezone(timedelta(hours=7), "ICT")  # fixed offset: no tzdata needed


@dataclass(frozen=True)
class Alert:
    event: Literal["paused", "resumed"]
    reason: Literal["quota", "auth"] | None = None
    resume_at: datetime | None = None


class AlertClient(Protocol):
    async def notify(self, alert: Alert) -> None: ...

    async def aclose(self) -> None: ...


_REASON_TEXT = {
    "quota": "Gmail daily quota reached.",
    "auth": "Gmail login refused (check SMTP_PASSWORD).",
}


def alert_text(alert: Alert, app_env: str) -> str:
    prefix = f"[mail-service {app_env}]"
    if alert.event == "resumed":
        return f"{prefix} Sending resumed."
    reason = _REASON_TEXT[alert.reason or "quota"]
    text = f"{prefix} Sending paused: {reason} Queued mail is kept."
    if alert.resume_at is not None:
        text += f" Next try about {alert.resume_at.astimezone(ICT):%H:%M} ICT."
    return text


class AlertDeliveryError(Exception):
    """A failed alert send. Fixed text; carries only an HTTP status or an exception class name."""

    def __init__(self, http_status: int | None = None, exc_type: str | None = None) -> None:
        super().__init__("alert delivery failed")
        self.http_status = http_status
        self.exc_type = exc_type


class ZaloAlertClient:
    """Posts alert text to one Zalo chat (R1, security R-C).

    The URL carries the token, so it is built inside `notify` and never kept. Errors are
    re-raised as `AlertDeliveryError` outside the `except` block, so no `__context__` (whose
    text can hold the URL) is chained.
    """

    def __init__(
        self,
        token: SecretStr,
        chat_id: SecretStr,
        app_env: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token = token
        self._chat_id = chat_id
        self._app_env = app_env
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(5.0, connect=3.0),
            follow_redirects=False,
            trust_env=False,  # no .netrc or environment proxy ever sees the token (Q71)
            transport=transport,
        )

    def __repr__(self) -> str:
        return f"ZaloAlertClient(app_env={self._app_env!r})"

    async def notify(self, alert: Alert) -> None:
        # The URL (token) and payload (chat id) live only in `_post`'s frame, which has returned
        # by now: this frame, the only one in the raised error's traceback, holds neither.
        status, failed = await self._post(alert)
        if status is not None or failed is not None:
            raise AlertDeliveryError(http_status=status, exc_type=failed)

    async def _post(self, alert: Alert) -> tuple[int | None, str | None]:
        """Returns `(http_status, exc_type)`; both None means delivered. Never raises."""
        url = (
            f"https://{ZALO_API_HOST}{ZALO_SEND_PATH.format(token=self._token.get_secret_value())}"
        )
        parsed = httpx.URL(url)
        if parsed.scheme != "https" or parsed.host != ZALO_API_HOST or parsed.query:
            return None, "InvalidAlertUrl"
        payload = {
            "chat_id": self._chat_id.get_secret_value(),
            "text": alert_text(alert, self._app_env),
        }
        try:
            response = await self._http.post(url, json=payload)
        except Exception as exc:
            name = type(exc).__qualname__
            del exc
            return None, name
        if not response.is_success:
            return response.status_code, None
        return None, "ZaloNotOk" if _body_says_not_ok(response) else None

    async def aclose(self) -> None:
        await self._http.aclose()


def _body_says_not_ok(response: httpx.Response) -> bool:
    """`{"ok": false}` is a failure. The body is read for that one flag and never kept."""
    try:
        body = response.json()
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("ok") is False


def build_alert_client(settings: Settings) -> AlertClient | None:
    """None unless both keys are set (staging and local run without them, Q72c)."""
    token, chat_id = settings.alert_zalo_bot_token, settings.alert_zalo_chat_id
    if token is None or chat_id is None:
        return None
    return ZaloAlertClient(token, chat_id, settings.app_env)
