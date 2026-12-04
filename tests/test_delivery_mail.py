import dataclasses
from email.message import EmailMessage

import pytest

from app.delivery.mail import OutboundMail, parse_single_recipient

SENTINEL = "SentinelAddr.9f3a"


@pytest.mark.parametrize("value", ["a@example.com", "A.B+tag@sub.example.com"])
def test_parse_single_recipient_accepts_plain_address(value: str) -> None:
    assert parse_single_recipient(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "a@x.com, b@y.com",
        "a@x.com; b@y.com",
        "An <a@x.com>",
        "a@x.com\r\nBcc: c@z.com",
        "a@x.com\n",
        "",
        "   ",
        "no-at-sign",
        "@x.com",
        "a@",
        "a b@x.com",
    ],
)
def test_parse_single_recipient_rejects(value: str) -> None:
    with pytest.raises(ValueError, match="invalid recipient"):
        parse_single_recipient(value)


def test_invalid_recipient_error_hides_value() -> None:
    for value in (f"{SENTINEL}@", f"{SENTINEL}@x.com, b@y.com", f"{SENTINEL} <a@x.com>"):
        with pytest.raises(ValueError) as exc:
            parse_single_recipient(value)
        assert str(exc.value) == "invalid recipient"
        assert SENTINEL not in repr(exc.value)
        assert exc.value.__cause__ is None
        assert exc.value.__context__ is None


def _mail(**overrides: object) -> OutboundMail:
    msg = EmailMessage()
    msg["Subject"] = "SentinelSubject"
    msg.set_content("SentinelBody")
    fields: dict[str, object] = {
        "id": "msg_x",
        "type": "TEST_TYPE",
        "app": "test-app",
        "priority": "normal",
        "to": f"{SENTINEL}@example.com",
        "message": msg,
    }
    return OutboundMail(**{**fields, **overrides})  # type: ignore[arg-type]


def test_outbound_mail_fields() -> None:
    assert _mail(priority="high").priority == "high"
    with pytest.raises(ValueError):
        _mail(priority="urgent")
    with pytest.raises(dataclasses.FrozenInstanceError):
        _mail().id = "other"  # type: ignore[misc]
    with pytest.raises(ValueError, match="invalid recipient"):
        _mail(to="a@x.com, b@y.com")


def test_outbound_mail_repr_hides_recipient_and_message() -> None:
    text = repr(_mail()) + str(_mail())
    for hidden in (SENTINEL, "SentinelSubject", "SentinelBody", "@example.com"):
        assert hidden not in text
    for shown in ("msg_x", "TEST_TYPE", "test-app"):
        assert shown in text
