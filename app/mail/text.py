"""`PlainText`: the only free-text type a mail data model may use (debt #86).

A mail template escapes free text (R4) but cannot stop a caller from putting a URL, an e-mail
address or a domain name into it, which would slip past the link-origin check. `PlainText`
rejects those at validation. Leaf module: stdlib and pydantic only.
"""

import re
import unicodedata
from typing import Annotated, Any

from pydantic import AfterValidator, GetJsonSchemaHandler, StringConstraints
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema

_REASON = "plain_text_link"
_MESSAGE = (
    "Plain text only: links, e-mail addresses, domain names and control characters are not allowed"
)
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})
_SCHEMES = r"https?|ftp|file|mailto|javascript|vbscript|data|tel|sms"
_LINKISH = re.compile(
    r"://"
    r"|www\."
    r"|\w@\w"
    rf"|\b(?:{_SCHEMES}):\S"
    r"|(?<!\w)(?:[\w-]+\.)+[^\W\d_]{2,24}(?!\w)"  # domain-shaped token
    r"|(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])"  # dotted quad
)


def _reject() -> PydanticCustomError:
    return PydanticCustomError(_REASON, _MESSAGE)  # fixed text, never the value (R1)


def _check_plain_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).strip()
    if any(unicodedata.category(ch) in _FORBIDDEN_CATEGORIES for ch in value):
        raise _reject()
    probe = value.replace("。", ".").casefold()
    if _LINKISH.search(probe):
        raise _reject()
    return value


class _PlainTextMarker:
    """Marks a field as `PlainText` for the registry and the JSON Schema (`x-plain-text`)."""

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(schema)
        json_schema["x-plain-text"] = True
        json_schema["description"] = (
            f"Plain text, one line. Links, e-mail addresses, domain names and control characters"
            f" are rejected with invalid_data reason {_REASON}."
        )
        return json_schema


PlainText = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    AfterValidator(_check_plain_text),
    _PlainTextMarker(),
]


def is_plain_text(metadata: Any) -> bool:
    """True when an `Annotated` metadata sequence carries the `PlainText` marker."""
    return any(isinstance(m, _PlainTextMarker) for m in metadata)
