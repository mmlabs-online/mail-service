import email
from email.message import EmailMessage
from email.policy import default

import pytest

from app.mail.types import Priority, RenderedMail
from app.render.message import build_email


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


def test_subject_crlf_from_data_collapsed() -> None:
    from pathlib import Path

    from app.render.env import Renderer

    r = Renderer([Path(".")]).compile_subject("{{ s }}")
    line = " ".join(r.render(s="x\r\nBcc: evil@example.com").split())
    msg = build_email(_rm(subject=line), to="a@example.com")
    assert msg["Bcc"] is None
    assert "\n" not in msg["Subject"]


@pytest.mark.parametrize(
    "to", ["a@example.com\r\nBcc: e@example.com", "a@example.com, b@example.com"]
)
def test_bad_recipient_raises(to: str) -> None:
    with pytest.raises(ValueError, match="invalid recipient") as exc:
        build_email(_rm(), to=to)
    assert "example.com" not in str(exc.value)
