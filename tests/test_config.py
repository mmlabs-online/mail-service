import json

import pytest
from pydantic import ValidationError
from pydantic_settings.exceptions import SettingsError

from app.core.config import Settings
from tests.conftest import PRODUCTION_ENV

SENTINEL = "SENTINEL-do-not-leak-9f3a"

REQUIRED = [
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "MAIL_FROM",
    "ORG_ADMIN_API_URL",
    "ORG_ADMIN_CREDENTIAL",
    "ALERT_ZALO_BOT_TOKEN",
    "ALERT_ZALO_CHAT_ID",
]


def _production(monkeypatch: pytest.MonkeyPatch, **overrides: str | None) -> None:
    env = {**PRODUCTION_ENV, **overrides}
    for key, value in env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)


def test_defaults_local_console(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV")
    s = Settings()
    assert s.app_env == "local"
    assert s.mail_transport == "console"
    assert s.docs_enabled is True
    assert s.transport_configured is True


@pytest.mark.parametrize("key", REQUIRED)
def test_production_requires_keys(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    _production(monkeypatch, **{key: None})
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert key in str(exc.value)


def test_production_lists_all_missing_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch, SMTP_USERNAME=None, MAIL_FROM=None, ALERT_ZALO_CHAT_ID=None)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "SMTP_USERNAME, MAIL_FROM, ALERT_ZALO_CHAT_ID" in str(exc.value)


def test_production_error_names_not_values(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(
        monkeypatch,
        SMTP_USERNAME=None,
        SMTP_PASSWORD=SENTINEL,
        ORG_ADMIN_CREDENTIAL=SENTINEL,
        ALERT_ZALO_BOT_TOKEN=SENTINEL,
    )
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "SMTP_USERNAME" in str(exc.value)
    assert SENTINEL not in str(exc.value)


@pytest.mark.parametrize("transport", ["console", "mailpit"])
def test_production_refuses_non_gmail_transport(
    monkeypatch: pytest.MonkeyPatch, transport: str
) -> None:
    _production(monkeypatch, MAIL_TRANSPORT=transport)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAIL_TRANSPORT" in str(exc.value)


def test_production_complete_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch)
    s = Settings()
    assert s.mail_transport == "gmail"
    assert s.docs_enabled is False


def test_staging_gmail_error_hides_allowlist_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("MAIL_TRANSPORT", "gmail")
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", f'["{SENTINEL}@example.com", 5]')
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert SENTINEL not in str(exc.value)


@pytest.mark.parametrize("transport", ["mailpit", "gmail"])
def test_staging_requires_allowlist(monkeypatch: pytest.MonkeyPatch, transport: str) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("MAIL_TRANSPORT", transport)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAIL_RECIPIENT_ALLOWLIST" in str(exc.value)


def test_staging_console_needs_no_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("MAIL_TRANSPORT", "console")
    s = Settings()
    assert s.mail_recipient_allowlist == []
    assert s.recipient_allowlist is None


def test_allowlist_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch, MAIL_RECIPIENT_ALLOWLIST=f'["{SENTINEL}@example.com"]')
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAIL_RECIPIENT_ALLOWLIST" in str(exc.value)
    assert SENTINEL.lower() not in str(exc.value).lower()  # entries are lowercased
    # Deterministic: the allowlist error wins over a missing key.
    _production(
        monkeypatch, SMTP_USERNAME=None, MAIL_RECIPIENT_ALLOWLIST=f'["{SENTINEL}@example.com"]'
    )
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAIL_RECIPIENT_ALLOWLIST" in str(exc.value)
    assert "SMTP_USERNAME" not in str(exc.value)
    assert SENTINEL.lower() not in str(exc.value).lower()


def test_allowlist_normalised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "MAIL_RECIPIENT_ALLOWLIST", '[" A@Example.COM ", "a@example.com", "b@example.com"]'
    )
    assert Settings().mail_recipient_allowlist == ["a@example.com", "b@example.com"]


@pytest.mark.parametrize(
    "entry",
    [
        "a@example.com,b@example.com",
        "Name <a@example.com>",
        "a@example.com\r\nBcc: x@example.com",
        "\u00e9@example.com",
        "\u212a@example.com",  # Kelvin sign: lower() turns it into ASCII "k"
        "a@ex\u00e4mple.com",  # parse_single_recipient accepts a non-ASCII domain
        "a(\u00e9)@example.com",  # it also normalises a non-ASCII comment away
        "",
        "a b@example.com",
        "a@b@example.com",
    ],
    ids=[
        "comma",
        "display_name",
        "crlf",
        "non_ascii",
        "kelvin",
        "non_ascii_domain",
        "non_ascii_comment",
        "empty",
        "whitespace_inside",
        "two_at",
    ],
)
def test_allowlist_bad_entry_refused(monkeypatch: pytest.MonkeyPatch, entry: str) -> None:
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", json.dumps([f"{SENTINEL}{entry}", entry]))
    with pytest.raises(ValidationError) as exc:
        Settings()
    text = str(exc.value)
    assert "MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address" in text
    assert SENTINEL not in text


def test_allowlist_non_json_refused_hides_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", f"{SENTINEL}@x.com")
    with pytest.raises(SettingsError) as exc:
        Settings()
    assert "mail_recipient_allowlist" in str(exc.value).lower()
    assert SENTINEL not in str(exc.value)


def _allowlist_settings(app_env: str, transport: str, entries: list[str]) -> Settings:
    kwargs: dict[str, object] = {"app_env": app_env, "mail_transport": transport}
    if transport == "mailpit" and app_env == "production":
        raise AssertionError("not a valid combination")
    if entries:
        kwargs["mail_recipient_allowlist"] = entries
    return Settings(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("app_env", "transport", "entries", "expected"),
    [
        ("local", "console", [], None),
        ("test", "console", ["a@example.com"], frozenset({"a@example.com"})),
        ("staging", "console", [], None),
        ("staging", "mailpit", ["a@example.com"], frozenset({"a@example.com"})),
    ],
    ids=["local_empty", "test_entries", "staging_console", "staging_mailpit"],
)
def test_recipient_allowlist_property(
    app_env: str, transport: str, entries: list[str], expected: frozenset[str] | None
) -> None:
    assert _allowlist_settings(app_env, transport, entries).recipient_allowlist == expected


def test_recipient_allowlist_none_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch)
    assert Settings().recipient_allowlist is None


def test_recipient_allowlist_fail_closed() -> None:
    s = _allowlist_settings("staging", "mailpit", ["a@example.com"])
    s.mail_recipient_allowlist = []  # mutated after validation
    assert s.recipient_allowlist == frozenset()


def test_settings_repr_hides_addresses() -> None:
    s = Settings(
        mail_recipient_allowlist=[f"{SENTINEL.lower()}-a@example.com"],
        smtp_username=f"{SENTINEL}-user",
        mail_from=f"{SENTINEL}-from@example.com",
    )
    assert SENTINEL.lower() not in repr(s)
    assert SENTINEL not in repr(s)


def test_allowlist_parses_json_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", '["a@example.com"]')
    assert Settings().mail_recipient_allowlist == ["a@example.com"]


def test_invalid_value_error_hides_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_TRANSPORT", SENTINEL)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "mail_transport" in str(exc.value)
    assert SENTINEL not in str(exc.value)


def test_secrets_are_secretstr(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(
        monkeypatch,
        SMTP_PASSWORD=SENTINEL,
        ORG_ADMIN_CREDENTIAL=SENTINEL,
        ALERT_ZALO_BOT_TOKEN=SENTINEL,
    )
    assert SENTINEL not in repr(Settings())


@pytest.mark.parametrize(
    ("env", "override", "expected"),
    [
        ("local", None, True),
        ("test", None, True),
        ("staging", None, True),
        ("production", None, False),
    ],
)
def test_docs_enabled_defaults(
    monkeypatch: pytest.MonkeyPatch, env: str, override: str | None, expected: bool
) -> None:
    if env == "production":
        _production(monkeypatch)
    elif env == "staging":
        monkeypatch.setenv("APP_ENV", "staging")
    else:
        monkeypatch.setenv("APP_ENV", env)
    assert Settings().docs_enabled is expected


def test_docs_enabled_override(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch, API_DOCS_ENABLED="true")
    assert Settings().docs_enabled is True
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("MAIL_TRANSPORT", "console")  # gmail is refused in test
    monkeypatch.setenv("API_DOCS_ENABLED", "false")
    assert Settings().docs_enabled is False


@pytest.mark.parametrize(
    ("transport", "env", "expected"),
    [
        ("console", {}, True),
        ("mailpit", {}, True),
        ("gmail", {}, False),
        ("gmail", {"SMTP_USERNAME": "u", "SMTP_PASSWORD": "p", "MAIL_FROM": "f@example.com"}, True),
        ("gmail", {"SMTP_USERNAME": "u", "SMTP_PASSWORD": "p"}, False),
        ("gmail", {"SMTP_PASSWORD": "p", "MAIL_FROM": "f@example.com"}, False),
        ("gmail", {"SMTP_USERNAME": "u", "MAIL_FROM": "f@example.com"}, False),
    ],
)
def test_transport_configured(
    monkeypatch: pytest.MonkeyPatch, transport: str, env: dict[str, str], expected: bool
) -> None:
    monkeypatch.setenv("APP_ENV", "staging")  # gmail is refused in local and test
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", '["a@example.com"]')
    monkeypatch.setenv("MAIL_TRANSPORT", transport)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert Settings().transport_configured is expected


def test_app_origins_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_APP_ORIGINS", '{"calechip": ["https://calechip.mmlabs.online"]}')
    assert Settings().mail_app_origins == {"calechip": ["https://calechip.mmlabs.online"]}


def test_app_origins_unknown_app_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_APP_ORIGINS", '{"nope": ["https://a.example.com"]}')
    with pytest.raises(ValueError, match="MAIL_APP_ORIGINS"):
        Settings()


BAD_CANONICAL_ORIGINS = [
    "https://evil.example\\.calechip.example.test",
    "https://cale\nchip.example.test",
    "https://cale\tchip.example.test",
    " https://calechip.example.test",
    "https://calechip.example.test ",
    "https://a b.test",
    'https://calechip.example.test"onmouseover=x',
    "https://calechip.example.test<x>",
    "https://x\u200b.test",
    "https://b\u00fccher.example",
    "https://calechip.example.test:0",
    "https://calechip.example.test:65536",
    "https://calechip.example.test:",
    "https://calechip.example.test.",
    "https://-a.example.test",
    "https://[::1%25eth0]",
    "https://[nope]",
    "https://calechip.example.test?",
    "https://calechip.example.test#",
    "HTTPS://calechip.example.test",
]


@pytest.mark.parametrize(
    "origin",
    [
        "https://a.example.com/path",
        "https://a.example.com/",
        "https://a.example.com?x=1",
        "https://u:p@a.example.com",
        "https:///nohost",
        "a.example.com",
        *BAD_CANONICAL_ORIGINS,
    ],
)
def test_app_origins_bad_origin_rejected(monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    monkeypatch.setenv("MAIL_APP_ORIGINS", json.dumps({"simap": [origin]}))
    with pytest.raises(ValueError, match="MAIL_APP_ORIGINS"):
        Settings()


def test_app_origins_http_only_local_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_APP_ORIGINS", '{"simap": ["http://localhost:3000"]}')
    assert Settings().mail_app_origins == {"simap": ["http://localhost:3000"]}
    monkeypatch.setenv("APP_ENV", "staging")
    with pytest.raises(ValueError, match="https"):
        Settings()


def test_app_origins_error_hides_values(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "https://sentinel-origin-1f2e.example.com/secret-path"
    monkeypatch.setenv("MAIL_APP_ORIGINS", json.dumps({"simap": [sentinel]}))
    with pytest.raises(ValueError, match="MAIL_APP_ORIGINS") as exc:
        Settings()
    assert "sentinel-origin-1f2e" not in str(exc.value)


@pytest.mark.parametrize("app_env", ["local", "test"])
def test_gmail_refused_in_local_and_test(monkeypatch: pytest.MonkeyPatch, app_env: str) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("MAIL_TRANSPORT", "gmail")
    monkeypatch.setenv("SMTP_USERNAME", SENTINEL + "-user")
    monkeypatch.setenv("SMTP_PASSWORD", SENTINEL + "-pw")
    monkeypatch.setenv("MAIL_FROM", SENTINEL + "@example.com")
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAIL_TRANSPORT" in str(exc.value)
    assert SENTINEL not in str(exc.value)


def test_gmail_allowed_in_staging_with_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("MAIL_TRANSPORT", "gmail")
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", '["a@example.com"]')
    assert Settings().mail_transport == "gmail"


def test_mailpit_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings()
    assert settings.mailpit_host == "localhost"
    assert settings.mailpit_port == 1025
    monkeypatch.setenv("MAILPIT_PORT", "70000")
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "70000" not in str(exc.value)


@pytest.mark.parametrize("env", ["local", "test"])
@pytest.mark.parametrize(
    "host", ["localhost", "127.0.0.1", "::1", "mailpit", "host.docker.internal"]
)
def test_mailpit_local_hosts_allowed(monkeypatch: pytest.MonkeyPatch, env: str, host: str) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("MAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("MAILPIT_HOST", host)
    assert Settings().mailpit_host == host


@pytest.mark.parametrize("env", ["local", "test"])
def test_mailpit_remote_host_refused_names_key_only(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("MAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("MAILPIT_HOST", f"{SENTINEL}.example.com")
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAILPIT_HOST" in str(exc.value)
    assert SENTINEL not in str(exc.value)


@pytest.mark.parametrize("env", ["local", "test", "staging"])
@pytest.mark.parametrize("port", [25, 465, 587])
def test_mailpit_real_mail_ports_refused(
    monkeypatch: pytest.MonkeyPatch, env: str, port: int
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("MAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("MAIL_RECIPIENT_ALLOWLIST", '["a@example.com"]')
    monkeypatch.setenv("MAILPIT_PORT", str(port))
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "MAILPIT_PORT" in str(exc.value)


def test_mailpit_gate_ignored_for_other_transports(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILPIT_HOST", "smtp.example.com")
    monkeypatch.setenv("MAILPIT_PORT", "25")
    assert Settings().mail_transport == "console"


@pytest.mark.parametrize("origin", ["https://CALECHIP.Example.test:443", "https://[::1]:8443"])
def test_app_origins_canonicalisable_forms_accepted(
    monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    monkeypatch.setenv("MAIL_APP_ORIGINS", json.dumps({"simap": [origin]}))
    assert Settings().mail_app_origins == {"simap": [origin]}


def test_alert_settings_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    chat = "SENTINEL-CHAT-id"
    token = "SENTINEL-TOKEN-a1B2c3D4e5F6g7H8"
    _production(monkeypatch, ALERT_ZALO_BOT_TOKEN=token, ALERT_ZALO_CHAT_ID=chat)
    settings = Settings()
    assert token not in repr(settings) and chat not in repr(settings)
    assert token not in str(settings) and chat not in str(settings)
    _production(
        monkeypatch, ALERT_ZALO_BOT_TOKEN=token, ALERT_ZALO_CHAT_ID=chat, SMTP_USERNAME=None
    )
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert token not in str(exc.value) and chat not in str(exc.value)


@pytest.mark.parametrize("bad", ["a/b?c#d" + "x" * 20, "short", "x" * 201, "tok en" + "x" * 20])
def test_bad_token_charset_refused(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    _production(monkeypatch, ALERT_ZALO_BOT_TOKEN=bad)
    with pytest.raises(ValidationError) as exc:
        Settings()
    text = str(exc.value)
    assert "ALERT_ZALO_BOT_TOKEN" in text
    assert bad not in text


def test_token_charset_checked_outside_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALERT_ZALO_BOT_TOKEN", "a/b")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("ALERT_ZALO_BOT_TOKEN", "123456:ABC-def_" + "x" * 10)
    assert Settings().alert_zalo_bot_token is not None


def test_production_gate_still_requires_alert_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    _production(monkeypatch, ALERT_ZALO_BOT_TOKEN=None, ALERT_ZALO_CHAT_ID=None)
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "ALERT_ZALO_BOT_TOKEN, ALERT_ZALO_CHAT_ID must be set in production" in str(exc.value)
