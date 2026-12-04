"""Test-only example types (never registered in production)."""

from pydantic import AwareDatetime, Field, HttpUrl

from app.mail.text import PlainText
from app.registry import MailData, MailType


class ExampleData(MailData):
    recipient_name: PlainText = Field(max_length=100)
    note: PlainText = Field(max_length=200)
    starts_at: AwareDatetime
    link: HttpUrl
    org_name: PlainText | None = Field(default=None, max_length=100)


SIMAP_EXAMPLE_NOTICE = MailType(
    name="SIMAP_EXAMPLE_NOTICE",
    app="simap",
    data=ExampleData,
    template="example/notice",
    layout="mmlabs",
    subject="Thông báo cho {{ recipient_name }} & {{ note }}",
    link_fields=("link",),
)

CALECHIP_EXAMPLE_NOTICE = MailType(
    name="CALECHIP_EXAMPLE_NOTICE",
    app="calechip",
    data=ExampleData,
    template="example/notice",
    layout="calechip",
    subject="Thông báo cho {{ recipient_name }} & {{ note }}",
    link_fields=("link",),
)
