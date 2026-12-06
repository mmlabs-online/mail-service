from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictStr

from app.api.recipient import strict_recipient
from app.api.schemas import Locale, MailDataIn, TypeName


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
