from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.delivery.alerts import Alert, alert_text

# 2026-12-04 10:05 UTC = 17:05 ICT
RESUME = datetime(2026, 12, 4, 10, 5, tzinfo=UTC)


@pytest.mark.parametrize(
    ("alert", "env", "text"),
    [
        (
            Alert("paused", "quota", RESUME),
            "production",
            "[mail-service production] Sending paused: Gmail daily quota reached. "
            "Queued mail is kept. Next try about 17:05 ICT.",
        ),
        (
            Alert("paused", "auth", RESUME),
            "staging",
            "[mail-service staging] Sending paused: Gmail login refused (check SMTP_PASSWORD). "
            "Queued mail is kept. Next try about 17:05 ICT.",
        ),
        (Alert("resumed", "quota"), "production", "[mail-service production] Sending resumed."),
        (Alert("resumed"), "staging", "[mail-service staging] Sending resumed."),
    ],
)
def test_alert_text_exact(alert: Alert, env: str, text: str) -> None:
    assert alert_text(alert, env) == text


def test_alert_text_converts_any_offset_to_ict() -> None:
    other = RESUME.astimezone(timezone(timedelta(hours=-5)))
    assert alert_text(Alert("paused", "quota", other), "production").endswith("about 17:05 ICT.")


def test_alert_dataclass_fields_are_enums_only() -> None:
    assert set(Alert.__dataclass_fields__) == {"event", "reason", "resume_at"}
