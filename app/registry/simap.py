"""simap mail types (spec §5, decisions M9/M13)."""

from pydantic import AwareDatetime, Field, HttpUrl

from app.mail.text import PlainText
from app.mail.types import Priority
from app.registry.model import MailData, MailType


class Device(MailData):
    name: PlainText = Field(max_length=120)
    code: PlainText | None = Field(default=None, max_length=60)  # simap: inventory number
    type: PlainText | None = Field(default=None, max_length=60)


class DeviceAssignData(MailData):
    member_name: PlainText = Field(max_length=100)
    device: Device
    assigned_by: PlainText = Field(max_length=100)
    assigned_at: AwareDatetime
    link: HttpUrl | None = None  # D3: checked against MAIL_APP_ORIGINS["simap"]


SIMAP_DEVICE_ASSIGN = MailType(
    name="SIMAP_DEVICE_ASSIGN",
    app="simap",
    data=DeviceAssignData,
    template="simap/device_assign",
    layout="mmlabs",
    subject="A device was assigned to you: {{ device.name }}",
    link_fields=("link",),
    priority=Priority.NORMAL,
)

TYPES: tuple[MailType, ...] = (SIMAP_DEVICE_ASSIGN,)
