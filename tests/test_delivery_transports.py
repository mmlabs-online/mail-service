import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any, ClassVar

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.delivery.errors import MailDeliveryError
from app.delivery.mail import OutboundMail
from app.delivery.transports import (
    ConsoleTransport,
    GmailSmtpTransport,
    MailpitTransport,
    build_transport,
)

ADDRESS = "bob.secret@example.com"
TOKEN = "SentinelToken0123456789"
PASSWORD = "SentinelPassword-app"
FROM = "sender@mmlabs.test"


class FakeSMTP:
    """Stands in for `smtplib.SMTP`; `fail` maps a method name to the exception it raises."""

    instances: ClassVar[list["FakeSMTP"]] = []
    fail: ClassVar[dict[str, BaseException]] = {}

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.args = (host, port, timeout)
        self.calls: list[str] = []
        self.context: ssl.SSLContext | None = None
        self.login_args: tuple[str, str] | None = None
        self.message: EmailMessage | None = None
        self.from_addr: str | None = None
        self.to_addrs: list[str] | None = None
        FakeSMTP.instances.append(self)
        self._maybe_fail("connect")

    def _maybe_fail(self, name: str) -> None:
        if name in FakeSMTP.fail:
            raise FakeSMTP.fail[name]

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *exc: object) -> None:
        self.calls.append("quit")
        self._maybe_fail("quit")

    def ehlo(self) -> None:
        self.calls.append("ehlo")

    def starttls(self, *, context: ssl.SSLContext) -> None:
        self.calls.append("starttls")
        self.context = context
        self._maybe_fail("starttls")

    def login(self, user: str, password: str) -> None:
        self.calls.append("login")
        self.login_args = (user, password)
        self._maybe_fail("login")

    def send_message(
        self, msg: EmailMessage, from_addr: str | None = None, to_addrs: list[str] | None = None
    ) -> None:
        self.calls.append("send_message")
        self.message = msg
        self.from_addr = from_addr
        self.to_addrs = to_addrs
        self._maybe_fail("send_message")


@pytest.fixture(autouse=True)
def _reset_fake() -> None:
    FakeSMTP.instances = []
    FakeSMTP.fail = {}


def _gmail() -> GmailSmtpTransport:
    return GmailSmtpTransport(
        host="smtp.gmail.com",
        port=587,
        username="sender@mmlabs.test",
        password=SecretStr(PASSWORD),
        from_address=FROM,
        smtp_factory=FakeSMTP,  # type: ignore[arg-type]
    )


def _mailpit() -> MailpitTransport:
    return MailpitTransport(
        host="mailpit.test",
        port=1025,
        from_address=FROM,
        smtp_factory=FakeSMTP,  # type: ignore[arg-type]
    )


def _msg(**headers: str) -> EmailMessage:
    msg = EmailMessage()
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    msg["Subject"] = "Verify"
    msg.set_content(f"Open {TOKEN}")
    msg.add_alternative(f"<html><a>{TOKEN}</a></html>", subtype="html")
    return msg


def _mail(**headers: str) -> OutboundMail:
    return OutboundMail(
        id="msg_x",
        type="TEST_TYPE",
        app="app",
        priority="normal",
        to=ADDRESS,
        message=_msg(**headers),
    )


async def test_gmail_starttls_tls12_and_login() -> None:
    await _gmail().send(_mail())
    (smtp,) = FakeSMTP.instances
    assert smtp.args == ("smtp.gmail.com", 587, 15.0)
    assert smtp.calls == ["ehlo", "starttls", "ehlo", "login", "send_message", "quit"]
    assert smtp.context is not None
    assert smtp.context.check_hostname is True
    assert smtp.context.verify_mode == ssl.CERT_REQUIRED
    assert smtp.context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert smtp.login_args == ("sender@mmlabs.test", PASSWORD)
    assert smtp.from_addr == FROM
    assert smtp.to_addrs == [ADDRESS]


async def test_gmail_sets_from_and_to_only_when_absent() -> None:
    mail = _mail()
    transport = _gmail()
    await transport.send(mail)
    await transport.send(mail)  # a retry must not duplicate headers
    msg = FakeSMTP.instances[-1].message
    assert msg is not None
    assert msg.get_all("From") == [f"mmlabs <{FROM}>"]
    assert msg.get_all("To") == [ADDRESS]
    assert msg["Subject"] == "Verify"
    assert msg.get_body(preferencelist=("plain",)) is not None
    assert msg.get_body(preferencelist=("html",)) is not None

    await transport.send(_mail(From="Custom <custom@example.com>", To=ADDRESS))
    kept = FakeSMTP.instances[-1].message
    assert kept is not None
    assert kept["From"] == "Custom <custom@example.com>"
    assert kept.get_all("To") == [ADDRESS]


@pytest.mark.parametrize("to_header", [f"{ADDRESS}, other@example.com", "other@example.com"])
async def test_message_to_header_must_match_recipient(to_header: str) -> None:
    with pytest.raises(MailDeliveryError) as exc:
        await _gmail().send(_mail(To=to_header))
    assert exc.value.kind == "permanent"
    assert FakeSMTP.instances == []


@pytest.mark.parametrize("header", ["Cc", "Bcc"])
async def test_cc_or_bcc_header_refused(header: str) -> None:
    with pytest.raises(MailDeliveryError) as exc:
        await _gmail().send(_mail(**{header: "other@example.com"}))
    assert exc.value.kind == "permanent"
    assert FakeSMTP.instances == []


async def test_starttls_not_offered_is_permanent() -> None:
    FakeSMTP.fail = {"starttls": smtplib.SMTPNotSupportedError("STARTTLS extension not supported")}
    with pytest.raises(MailDeliveryError) as exc:
        await _gmail().send(_mail())
    assert exc.value.kind == "permanent"
    assert "login" not in FakeSMTP.instances[0].calls
    assert "send_message" not in FakeSMTP.instances[0].calls


async def test_cert_error_is_permanent() -> None:
    FakeSMTP.fail = {"starttls": ssl.SSLCertVerificationError("certificate verify failed")}
    with pytest.raises(MailDeliveryError) as exc:
        await _gmail().send(_mail())
    assert exc.value.kind == "permanent"
    assert "send_message" not in FakeSMTP.instances[0].calls


@pytest.mark.parametrize(
    ("method", "error", "kind", "code"),
    [
        (
            "send_message",
            smtplib.SMTPResponseException(421, b"4.7.0 Try again later"),
            "transient",
            421,
        ),
        ("send_message", smtplib.SMTPDataError(451, b"4.3.0 Temporary failure"), "transient", 451),
        (
            "send_message",
            smtplib.SMTPDataError(550, b"5.4.5 Daily user sending quota exceeded"),
            "quota",
            550,
        ),
        (
            "send_message",
            smtplib.SMTPSenderRefused(550, b"5.4.5 Daily user sending limit exceeded", FROM),
            "quota",
            550,
        ),
        (
            "send_message",
            smtplib.SMTPDataError(550, b"5.4.5"),
            "quota",
            550,
        ),
        (
            "send_message",
            smtplib.SMTPDataError(550, b"5.7.1 blocked [45.4.5.12]"),
            "permanent",
            550,
        ),
        ("send_message", smtplib.SMTPDataError(550, b"5.7.1 id 125.4.5 x"), "permanent", 550),
        ("send_message", smtplib.SMTPDataError(550, b"5.4.51 x"), "permanent", 550),
        ("send_message", smtplib.SMTPDataError(552, b"5.4.5 x"), "permanent", 552),
        ("connect", smtplib.SMTPResponseException(550, b"5.4.5 x"), "permanent", 550),
        (
            "send_message",
            smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"5.4.5 Daily limit")}),
            "permanent",
            550,
        ),
        (
            "login",
            smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"),
            "auth",
            535,
        ),
        (
            "login",
            smtplib.SMTPAuthenticationError(534, b"5.7.9 Application-specific password"),
            "auth",
            534,
        ),
        (
            "send_message",
            smtplib.SMTPDataError(554, f"5.7.0 rejected {ADDRESS} {TOKEN} <html".encode()),
            "permanent",
            554,
        ),
        (
            "send_message",
            smtplib.SMTPRecipientsRefused({ADDRESS: (450, b"4.2.1 mailbox busy")}),
            "transient",
            450,
        ),
        (
            "send_message",
            smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"5.1.1 no such user")}),
            "permanent",
            550,
        ),
        (
            "send_message",
            smtplib.SMTPSenderRefused(553, f"5.1.8 bad sender {ADDRESS}".encode(), FROM),
            "permanent",
            553,
        ),
        ("connect", TimeoutError("timed out"), "transient", None),
        ("connect", ConnectionRefusedError("refused"), "transient", None),
        ("send_message", smtplib.SMTPServerDisconnected("gone"), "transient", None),
        ("connect", OSError("no route"), "transient", None),
    ],
)
async def test_classification(method: str, error: BaseException, kind: str, code: Any) -> None:
    FakeSMTP.fail = {method: error}
    with pytest.raises(MailDeliveryError) as exc:
        await _gmail().send(_mail())
    assert exc.value.kind == kind
    assert exc.value.smtp_code == code
    # No chained SMTP reply (it echoes the recipient) in tracebacks or logs.
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None
    text = str(exc.value) + repr(exc.value)
    assert ADDRESS not in text
    assert TOKEN not in text
    assert "<html" not in text
    assert "rejected" not in text


def test_password_never_in_repr() -> None:
    settings = Settings(
        app_env="staging",
        mail_transport="gmail",
        mail_recipient_allowlist=[ADDRESS],
        smtp_username="u",
        smtp_password=SecretStr(PASSWORD),
        mail_from=FROM,
    )
    assert PASSWORD not in repr(_gmail())
    assert PASSWORD not in repr(build_transport(settings))
    assert PASSWORD not in repr(vars(build_transport(settings)))


async def test_mailpit_plain_smtp_no_login() -> None:
    await _mailpit().send(_mail())
    (smtp,) = FakeSMTP.instances
    assert smtp.args == ("mailpit.test", 1025, 15.0)
    assert smtp.calls == ["ehlo", "send_message", "quit"]
    assert smtp.from_addr == FROM
    assert smtp.to_addrs == [ADDRESS]


async def test_mailpit_errors_classified() -> None:
    FakeSMTP.fail = {"connect": ConnectionRefusedError("refused")}
    with pytest.raises(MailDeliveryError) as exc:
        await _mailpit().send(_mail())
    assert exc.value.kind == "transient"


@pytest.mark.parametrize("make", [_gmail, _mailpit])
async def test_quit_error_after_delivery_is_not_a_failure(make: Any) -> None:
    FakeSMTP.fail = {
        "quit": smtplib.SMTPResponseException(421, b"closing <" + TOKEN.encode() + b">")
    }
    await make().send(_mail())
    (smtp,) = FakeSMTP.instances
    assert smtp.calls[-2:] == ["send_message", "quit"]


@pytest.mark.parametrize("make", [_gmail, _mailpit])
async def test_quit_error_after_failed_send_keeps_original_error(make: Any) -> None:
    FakeSMTP.fail = {
        "send_message": smtplib.SMTPResponseException(
            550, b"no such user <" + TOKEN.encode() + b">"
        ),
        "quit": smtplib.SMTPResponseException(421, b"closing"),
    }
    with pytest.raises(MailDeliveryError) as exc:
        await make().send(_mail())
    assert exc.value.kind == "permanent"
    assert exc.value.smtp_code == 550
    assert TOKEN not in str(exc.value) + repr(exc.value)


async def test_console_transport_logs_id_and_type_only(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        await ConsoleTransport().send(_mail())
    assert "mail_console id=msg_x type=TEST_TYPE" in caplog.text
    for hidden in (ADDRESS, "bob.secret", "Verify", TOKEN):
        assert hidden not in caplog.text
    assert FakeSMTP.instances == []


def test_build_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    assert isinstance(build_transport(Settings()), ConsoleTransport)
    assert isinstance(build_transport(Settings(mail_transport="mailpit")), MailpitTransport)
    staging: dict[str, Any] = {
        "app_env": "staging",
        "mail_transport": "gmail",
        "mail_recipient_allowlist": [ADDRESS],
    }
    configured = Settings(
        **staging, smtp_username="u", smtp_password=SecretStr(PASSWORD), mail_from=FROM
    )
    assert isinstance(build_transport(configured), GmailSmtpTransport)
    with pytest.raises(ValueError) as exc:
        build_transport(Settings(**staging, smtp_password=SecretStr(PASSWORD)))
    assert "SMTP_USERNAME" in str(exc.value)
    assert PASSWORD not in str(exc.value)


async def test_no_real_smtp_guard_blocks_default_factory(real_network_calls: list[str]) -> None:
    transport = GmailSmtpTransport(
        host="smtp.gmail.com",
        port=587,
        username="u",
        password=SecretStr(PASSWORD),
        from_address=FROM,
    )
    with pytest.raises(MailDeliveryError):
        await transport.send(_mail())
    assert real_network_calls == ["smtplib.SMTP"]
