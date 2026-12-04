import re
from pathlib import Path

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"

SPEC_KEYS = {
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "MAIL_FROM",
    "ORG_ADMIN_API_URL",
    "ORG_ADMIN_CREDENTIAL",
    "MAIL_TRANSPORT",
    "MAIL_RECIPIENT_ALLOWLIST",
    "ALERT_ZALO_BOT_TOKEN",
    "ALERT_ZALO_CHAT_ID",
}


def _lines() -> list[str]:
    return [
        line
        for line in ENV_EXAMPLE.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]


def test_env_example_lists_spec_keys_without_values() -> None:
    lines = _lines()
    assert all(re.fullmatch(r"[A-Z][A-Z0-9_]*=", line) for line in lines)
    assert {line.rstrip("=") for line in lines} >= SPEC_KEYS


def test_env_example_covers_every_setting() -> None:
    names = {line.rstrip("=") for line in _lines()}
    assert {f.upper() for f in Settings.model_fields} <= names
