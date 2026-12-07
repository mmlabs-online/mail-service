"""Settings from the environment only (R6). Names are listed in `.env.example`, never values."""

import re
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.delivery.mail import parse_single_recipient
from app.mail.apps import APP_KEYS
from app.render.links import parse_origin

MAILPIT_LOCAL_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "mailpit", "host.docker.internal"}
)
_ZALO_TOKEN_RE = re.compile(r"[A-Za-z0-9:_-]{20,200}")
MAILPIT_BLOCKED_PORTS = frozenset({25, 465, 587})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,  # never print env values in validation errors (R1, R6)
    )

    app_env: Literal["local", "test", "staging", "production"] = "local"
    app_version: str = "dev"  # set by the release build (APP_VERSION)

    # Swagger UI and `/openapi.json`: unset = on everywhere except production.
    api_docs_enabled: bool | None = None

    mail_transport: Literal["console", "mailpit", "gmail"] = "console"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, repr=False)
    smtp_password: SecretStr | None = None
    mail_from: str | None = Field(default=None, repr=False)
    # JSON list in the env; `repr=False` keeps the addresses out of `repr(settings)` (R1).
    mail_recipient_allowlist: list[str] = Field(default_factory=list, repr=False)
    mailpit_host: str = "localhost"
    mailpit_port: int = Field(default=1025, ge=1, le=65535)

    org_admin_api_url: str | None = None
    org_admin_credential: SecretStr | None = None

    # App key -> allowed link origins (JSON in the env); MAIL-006 replaces this source.
    mail_app_origins: dict[str, list[str]] = Field(default_factory=dict)

    alert_zalo_bot_token: SecretStr | None = None
    alert_zalo_chat_id: SecretStr | None = None  # identifies Ming: keep out of repr and logs

    @field_validator("alert_zalo_bot_token", mode="after")
    @classmethod
    def _token_charset(cls, token: SecretStr | None) -> SecretStr | None:
        """The token goes into a URL path: it must not add a path, query or fragment (R-C)."""
        if token is not None and not _ZALO_TOKEN_RE.fullmatch(token.get_secret_value()):
            raise ValueError("ALERT_ZALO_BOT_TOKEN has characters or a length that is not allowed")
        return token

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env != "production"

    @property
    def recipient_allowlist(self) -> frozenset[str] | None:
        """The allowlist the dispatcher enforces. An empty frozenset suppresses everything.

        `None` means no allowlist. Staging with a non-console transport fails closed: if the
        entries were emptied after validation, nothing may be sent.
        """
        if self.app_env == "production":
            return None
        if self.mail_recipient_allowlist:
            return frozenset(self.mail_recipient_allowlist)
        if self.app_env == "staging" and self.mail_transport != "console":
            return frozenset()
        return None

    @field_validator("mail_recipient_allowlist", mode="after")
    @classmethod
    def _normalise_allowlist(cls, entries: list[str]) -> list[str]:
        """ASCII check before `lower()` (the Kelvin sign lowercases to ASCII `k`). Fixed message."""
        normalised: set[str] = set()
        ok = True
        for raw in entries:
            entry = raw.strip()
            try:
                if not entry.isascii():
                    raise ValueError
                normalised.add(parse_single_recipient(entry).lower())
            except ValueError:
                ok = False
        if not ok:  # raised outside the handler: nothing is chained (R1)
            raise ValueError(
                "MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address"
            )
        return sorted(normalised)

    @property
    def transport_configured(self) -> bool:
        if self.mail_transport == "gmail":
            return bool(self.smtp_username and self.smtp_password and self.mail_from)
        return True

    @model_validator(mode="after")
    def _production_gate(self) -> Self:
        """Production refuses to start without every key; messages carry names, never values."""
        if self.app_env != "production":
            return self
        if self.mail_transport != "gmail":
            raise ValueError("MAIL_TRANSPORT must be gmail in production")
        if self.mail_recipient_allowlist:
            raise ValueError("MAIL_RECIPIENT_ALLOWLIST must not be set in production")
        required: list[tuple[str, object]] = [
            ("SMTP_USERNAME", self.smtp_username),
            ("SMTP_PASSWORD", self.smtp_password),
            ("MAIL_FROM", self.mail_from),
            ("ORG_ADMIN_API_URL", self.org_admin_api_url),
            ("ORG_ADMIN_CREDENTIAL", self.org_admin_credential),
            ("ALERT_ZALO_BOT_TOKEN", self.alert_zalo_bot_token),
            ("ALERT_ZALO_CHAT_ID", self.alert_zalo_chat_id),
        ]
        missing = [name for name, value in required if not value]
        if missing:
            raise ValueError(f"{', '.join(missing)} must be set in production")
        return self

    @model_validator(mode="after")
    def _origins_gate(self) -> Self:
        """Messages name the key only, never a value (R1, R6)."""
        for app_key, origins in self.mail_app_origins.items():
            if app_key not in APP_KEYS:
                raise ValueError("MAIL_APP_ORIGINS has a key that is not a known app")
            for origin in origins:
                parsed = parse_origin(origin)
                if parsed is None:
                    raise ValueError("MAIL_APP_ORIGINS must hold origins as scheme://host[:port]")
                if parsed[0] == "http" and self.app_env not in ("local", "test"):
                    raise ValueError("MAIL_APP_ORIGINS must use https outside local and test")
        return self

    @model_validator(mode="after")
    def _staging_allowlist_gate(self) -> Self:
        if (
            self.app_env == "staging"
            and self.mail_transport != "console"
            and not self.mail_recipient_allowlist
        ):
            raise ValueError(
                "MAIL_RECIPIENT_ALLOWLIST must be set in staging unless MAIL_TRANSPORT=console"
            )
        return self

    @model_validator(mode="after")
    def _local_test_gmail_gate(self) -> Self:
        if self.mail_transport == "gmail" and self.app_env in ("local", "test"):
            raise ValueError("MAIL_TRANSPORT=gmail is only allowed in staging or production")
        return self

    @model_validator(mode="after")
    def _mailpit_gate(self) -> Self:
        """Mailpit is a generic plain-SMTP client: keep it away from real mail servers (R5)."""
        if self.mail_transport != "mailpit":
            return self
        if self.app_env in ("local", "test") and self.mailpit_host not in MAILPIT_LOCAL_HOSTS:
            raise ValueError("MAILPIT_HOST must be a local host in local or test")
        if self.app_env != "production" and self.mailpit_port in MAILPIT_BLOCKED_PORTS:
            raise ValueError("MAILPIT_PORT must not be a real mail submission port")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
