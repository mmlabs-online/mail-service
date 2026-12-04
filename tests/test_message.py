import email
from email.message import EmailMessage
from email.policy import default

import pytest

from app.mail.types import Priority, RenderedMail
from app.registry import Registry
from app.render.compose import compose
from app.render.message import build_email
from tests.conftest import ORIGINS
from tests.test_compose import GOOD


def _rm(**kw: str) -> RenderedMail:
    base = {"subject": "Chào Nguyễn", "html": "<p>Đặng Ánh</p>", "text": "Đặng Ánh"}
    return RenderedMail(type="SIMAP_X", app="simap", priority=Priority.NORMAL, **{**base, **kw})


def test_build_email_parts() -> None:
    msg = build_email(_rm(), to="a@example.com")
    assert msg.get_content_type() == "multipart/alternative"
    parts = list(msg.iter_parts())
    assert [p.get_content_type() for p in parts] == ["text/plain", "text/html"]
    assert all(p.get_content_charset() == "utf-8" for p in parts)
    assert msg["To"] == "a@example.com"
    assert msg["Subject"]
    assert msg["From"] is None


def test_vietnamese_subject_and_body_roundtrip() -> None:
    msg = build_email(_rm(), to="a@example.com")
    back = email.message_from_bytes(msg.as_bytes(), policy=default)
    assert isinstance(back, EmailMessage)
    assert back["Subject"] == "Chào Nguyễn"
    body = back.get_body(preferencelist=("plain",))
    html = back.get_body(preferencelist=("html",))
    assert body is not None
    assert html is not None
    assert body.get_content().strip() == "Đặng Ánh"
    assert "Đặng Ánh" in html.get_content()


def test_subject_crlf_from_data_collapsed(example_registry: Registry) -> None:
    rendered = compose(
        example_registry,
        caller_app="simap",
        type_name="SIMAP_EXAMPLE_NOTICE",
        data={**GOOD, "recipient_name": "x\r\nBcc: evil@example.com"},
        origins=ORIGINS,
    )
    assert "\r" not in rendered.subject
    assert "\n" not in rendered.subject
    msg = build_email(rendered, to="a@example.com")
    assert msg["Bcc"] is None


@pytest.mark.parametrize(
    "to",
    [
        "a@example.com\r\nBcc: e@example.com",
        "a@example.com, b@example.com",
        "a@",
        "foo",
        "<>",
        "@b.com",
        "a@b.com\x00",
        "a b@c.com",
        '"x@y.com" <a@b.com>',
        "=?utf-8?q?x=40y=2Ecom?= <a@b.com>",
        "a@b.com (comment)",
        "<a@b.com>",
        "a@b.com\u2028",
        "a@b.com ",
        " a@b.com",
    ],
)
def test_bad_recipient_raises(to: str) -> None:
    with pytest.raises(ValueError, match="invalid recipient") as exc:
        build_email(_rm(), to=to)
    assert str(exc.value) == "invalid recipient"
    assert exc.value.__cause__ is None


def test_valid_recipient_ok() -> None:
    assert build_email(_rm(), to="first.last+tag@sub.example.com")["To"] == (
        "first.last+tag@sub.example.com"
    )
