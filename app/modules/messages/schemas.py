from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictStr

from app.api.recipient import strict_recipient
from app.api.schemas import Locale, MailDataIn, TypeName
from app.delivery.status import ErrorKind, MailStatus


class MessageRequest(BaseModel):
    """No `cc`, `bcc`, `from`, `subject`, `priority` or `reply_to`: `extra="forbid"` refuses it."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    type: TypeName
    to: Annotated[StrictStr, Field(max_length=254), AfterValidator(strict_recipient)]
    locale: Locale | None = None  # reserved, v1 ignores it
    data: MailDataIn


class MessageAccepted(BaseModel):
    id: str
    status: Literal["queued"]


class MessageStatus(BaseModel):
    """Built field by field from a `StatusRecord`: never the app, recipient or data."""

    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    status: MailStatus
    attempts: int
    last_error_kind: ErrorKind | None
    created_at: datetime
    sent_at: datetime | None
