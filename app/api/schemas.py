"""Request field types shared by /v1/preview and /v1/messages (MAIL-004)."""

from typing import Annotated, Any

from pydantic import Field

TypeName = Annotated[str, Field(max_length=64)]
Locale = Annotated[str, Field(max_length=16)]
MailDataIn = dict[str, Any]
