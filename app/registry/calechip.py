"""calechip mails (`CALECHIP_*`): the five event notifications (MAIL-007a) and the two invitations
(MAIL-007b).

Ports `parseEventEmailRequest`, `renderEventEmail`, `parseInvitationEmailRequest` and
`renderInvitationEmail` from calechip's `supabase/functions/send-event-email/template.ts`.
"""

from datetime import date
from typing import Annotated, Final, Self
from urllib.parse import quote

from pydantic import AfterValidator, Field, StringConstraints, model_validator
from pydantic_core import PydanticCustomError

from app.mail.identifier import IDENTIFIER
from app.mail.text import PlainText
from app.mail.types import Priority
from app.registry.calechip_format import event_links, format_event_dates, format_event_weekdays
from app.registry.model import MailData, MailType

# TS `ORG_CODE_SHAPE`. The database constraint is the control; this refuses a malformed request.
OrgCode = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$", max_length=32),
    IDENTIFIER,
]
EventId = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", max_length=36
    ),
    IDENTIFIER,
]
# TS `GUEST_TOKEN`: a shared, non-expiring key to the event page (security consult F1).
GuestToken = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$", max_length=64), IDENTIFIER]


def _not_blank(value: str) -> str:
    """TS `nonEmpty`: `min_length` runs before PlainText strips, so check again after."""
    if not value:
        raise PydanticCustomError("blank_text", "Must not be blank")
    return value


Name = Annotated[PlainText, AfterValidator(_not_blank)]


class EventInfo(MailData):
    id: EventId
    name: Name = Field(min_length=1, max_length=500)
    start_date: date
    end_date: date
    location: PlainText | None = Field(default=None, max_length=500)  # blank = no row

    @model_validator(mode="after")
    def _end_not_before_start(self) -> Self:
        if self.end_date < self.start_date:
            raise PydanticCustomError("end_before_start", "end_date must not be before start_date")
        return self


class CalechipEventData(MailData):
    recipient_name: Name = Field(min_length=1, max_length=200)
    actor_name: Name = Field(min_length=1, max_length=200)
    org_code: OrgCode | None = None
    event: EventInfo


class CalechipInvitationMemberData(MailData):
    inviter_name: Name = Field(min_length=1, max_length=200)
    recipient_name: Name = Field(min_length=1, max_length=200)
    org_code: OrgCode | None = None
    event: EventInfo


class CalechipInvitationGuestData(MailData):
    inviter_name: Name = Field(min_length=1, max_length=200)
    event: EventInfo
    # Not in repr and not in model_dump: templates and the subject cannot see it, only
    # `guest_context` reads it (R1).
    guest_token: GuestToken = Field(repr=False, exclude=True)


def event_context(
    data: CalechipEventData | CalechipInvitationMemberData, url: str
) -> dict[str, str]:
    """Links and dates for the templates, built here and never from data (R4)."""
    event = data.event
    return {
        "logo_url": f"{url}/logo.png?v=2",
        "product_url": url,
        **event_links(data.org_code, event.id, url),
        "dates": format_event_dates(event.start_date, event.end_date),
        "weekdays": format_event_weekdays(event.start_date, event.end_date),
    }


def guest_context(data: CalechipInvitationGuestData, url: str) -> dict[str, str]:
    """The guest link is built here from the token (R4); a guest has no profile or org links."""
    event = data.event
    return {
        "logo_url": f"{url}/logo.png?v=2",
        "product_url": url,
        "button_url": f"{url}/guest/{quote(data.guest_token, safe='')}",
        "dates": format_event_dates(event.start_date, event.end_date),
        "weekdays": format_event_weekdays(event.start_date, event.end_date),
    }


def _type(name: str, kind: str, subject: str) -> MailType:
    return MailType(
        name=f"CALECHIP_{name}",
        app="calechip",
        data=CalechipEventData,
        template=f"calechip/{kind}",
        layout="calechip",
        subject=subject,
        link_fields=(),
        priority=Priority.NORMAL,
        context=event_context,
    )


# Subjects are code, from `wordsFor`; data values enter only as escaped template variables.
TYPES: Final = (
    _type("EVENT_CREATED", "event_created", "{{ actor_name }} announced {{ event.name }}"),
    _type("EVENT_INVITED", "event_invited", "{{ actor_name }} invited you to {{ event.name }}"),
    _type(
        "ATTENDANCE_APPROVED",
        "attendance_approved",
        "Your request to join {{ event.name }} was approved",
    ),
    _type(
        "ATTENDANCE_REJECTED",
        "attendance_rejected",
        "Your request to join {{ event.name }} was declined",
    ),
    _type("ATTENDANCE_REMOVED", "attendance_removed", "You were removed from {{ event.name }}"),
    MailType(
        name="CALECHIP_INVITATION_GUEST",
        app="calechip",
        data=CalechipInvitationGuestData,
        template="calechip/invitation_guest",
        layout="calechip",
        subject="{{ inviter_name }} invited you to {{ event.name }}",
        link_fields=(),
        priority=Priority.NORMAL,
        context=guest_context,
    ),
    MailType(
        name="CALECHIP_INVITATION_MEMBER",
        app="calechip",
        data=CalechipInvitationMemberData,
        template="calechip/invitation_member",
        layout="calechip",
        subject="{{ inviter_name }} invited you to {{ event.name }}",
        link_fields=(),
        priority=Priority.NORMAL,
        context=event_context,
    ),
)
