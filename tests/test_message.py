import email
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import default

import pytest
from pydantic import HttpUrl

from app.core.errors import InvalidDataError
from app.mail.types import InlinePart, Priority, RenderedMail
from app.registry import Registry
from app.render.assets import ASSETS_DIR
from app.render.compose import compose
from app.render.message import build_email
from tests.conftest import ORIGINS
from tests.fixtures.example_type import ExampleData
from tests.test_compose import GOOD

LOGO = ASSETS_DIR / "logo-text.png"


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


def test_subject_crlf_from_data_rejected(example_registry: Registry) -> None:
    with pytest.raises(InvalidDataError) as exc:
        compose(
            example_registry,
            caller_app="simap",
            type_name="SIMAP_EXAMPLE_NOTICE",
            data={**GOOD, "recipient_name": "x\r\nBcc: evil@example.com"},
            origins=ORIGINS,
        )
    assert exc.value.details == [{"field": "data.recipient_name", "reason": "plain_text_link"}]


def test_subject_crlf_backstop_collapsed(example_registry: Registry) -> None:
    # PlainText now refuses CR/LF; the renderer and build_email must still hold on their own.
    mail_type = example_registry.get("SIMAP_EXAMPLE_NOTICE")
    assert mail_type is not None
    model = ExampleData.model_construct(
        **{
            **GOOD,
            "recipient_name": "x\r\nBcc: evil@example.com",
            "starts_at": datetime(2026, 12, 4, 9, tzinfo=UTC),
            "link": HttpUrl("https://simap.example.test/x"),
            "org_name": None,
        }
    )
    subject, html, text = example_registry.renderer.render(
        mail_type, example_registry.subject_template(mail_type.name), model
    )
    rendered = RenderedMail(
        type=mail_type.name,
        app=mail_type.app,
        priority=mail_type.priority,
        subject=subject,
        html=html,
        text=text,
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


def _inline_rm(*parts: InlinePart) -> RenderedMail:
    return _rm(html='<p><img src="cid:pic@example.test"></p>', inline=parts)


PIC = InlinePart(
    cid="pic@example.test", maintype="image", subtype="png", data=b"\x89PNG\r\n\x1a\nx"
)


def test_inline_part_attached_once_as_related() -> None:
    msg = build_email(_inline_rm(PIC), to="a@example.com")
    assert msg.get_content_type() == "multipart/alternative"
    text, html = list(msg.iter_parts())
    assert text.get_content_type() == "text/plain"
    assert html.get_content_type() == "multipart/related"
    body, image = list(html.iter_parts())
    assert body.get_content_type() == "text/html"
    assert image.get_content_type() == "image/png"
    assert image["Content-ID"] == "<pic@example.test>"
    assert image.get_content_disposition() == "inline"
    assert image.get_filename() is None
    assert image.get_content() == PIC.data
    assert sum(1 for p in msg.walk() if p["Content-ID"] is not None) == 1


def test_build_twice_one_part_each() -> None:
    rendered = _inline_rm(PIC)
    for _ in range(2):
        msg = build_email(rendered, to="a@example.com")
        assert sum(1 for p in msg.walk() if p.get_content_type() == "image/png") == 1


def test_no_inline_parts_plain_alternative() -> None:
    msg = build_email(_rm(), to="a@example.com")
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]


def _example(registry: Registry, app: str) -> RenderedMail:
    data = {
        "recipient_name": "Ánh",
        "note": "hello",
        "starts_at": "2026-12-04T09:00:00+07:00",
        "link": f"https://{app}.example.test/x",
        "org_name": None,
    }
    return compose(
        registry,
        caller_app=app,
        type_name=f"{app.upper()}_EXAMPLE_NOTICE",
        data=data,
        origins=ORIGINS,
    )


def test_inline_logo_attached_once(example_registry: Registry) -> None:
    rendered = _example(example_registry, "simap")
    assert rendered.html.count("cid:logo-text@mmlabs.online") == 1
    msg = build_email(rendered, to="a@example.com")
    text, html = list(msg.iter_parts())
    assert (text.get_content_type(), html.get_content_type()) == ("text/plain", "multipart/related")
    body, image = list(html.iter_parts())
    assert body.get_content_type() == "text/html"
    assert image.get_content_type() == "image/png"
    assert [p["Content-ID"] for p in msg.walk() if p["Content-ID"] is not None] == [
        "<logo-text@mmlabs.online>"
    ]
    assert image.get_content_disposition() == "inline"
    assert image.get_filename() is None
    assert image.get_content() == LOGO.read_bytes()


def test_inline_part_only_when_cid_referenced(example_registry: Registry) -> None:
    rendered = _example(example_registry, "calechip")
    assert rendered.inline == ()
    msg = build_email(rendered, to="a@example.com")
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]
