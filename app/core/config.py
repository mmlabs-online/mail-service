"""Settings from the environment only (R6). Names are listed in `.env.example`, never values."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.mail.apps import APP_KEYS
from app.render.links import parse_origin

MAILPIT_LOCAL_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "mailpit", "host.docker.internal"}
)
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
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    mail_from: str | None = None
    mail_recipient_allowlist: list[str] = Field(default_factory=list)  # JSON list in the env
    mailpit_host: str = "localhost"
    mailpit_port: int = Field(default=1025, ge=1, le=65535)

    org_admin_api_url: str | None = None
    org_admin_credential: SecretStr | None = None

    # App key -> allowed link origins (JSON in the env); MAIL-006 replaces this source.
    mail_app_origins: dict[str, list[str]] = Field(default_factory=dict)

    alert_zalo_bot_token: SecretStr | None = None
    alert_zalo_chat_id: str | None = None

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env != "production"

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
            and self.mail_transport == "gmail"
            and not self.mail_recipient_allowlist
        ):
            raise ValueError(
                "MAIL_RECIPIENT_ALLOWLIST must be set in staging when MAIL_TRANSPORT=gmail"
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
