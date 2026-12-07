"""Admin alert seam (spec §7.3, M12).

R1: an `Alert` holds enums and a datetime only, so no mail content can reach it, and its text
comes from fixed templates. The text is sent to the channel and never logged.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol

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
