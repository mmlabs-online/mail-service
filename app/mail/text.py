"""`PlainText`: the only free-text type a mail data model may use (debt #86).

A mail template escapes free text (R4) but cannot stop a caller from putting a URL, an e-mail
address or a domain name into it, which would slip past the link-origin check. `PlainText`
rejects those at validation. Leaf module: stdlib and pydantic only.
"""

import re
import unicodedata
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, GetJsonSchemaHandler, StringConstraints
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema

_REASON = "plain_text_link"
_MESSAGE = (
    "Plain text only: links, e-mail addresses, domain names and control characters are not allowed"
)
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cn", "Zl", "Zp"})
# Default_Ignorable_Code_Point characters outside Cf (they are Mn/Lo/Zs): IDNA maps them to nothing,
# so `evil<U+FE0F>.com` would resolve as `evil.com`. The rest is Cf or Cn (forbidden above).
_IGNORABLE_RANGES = (
    (0x034F, 0x034F),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFFA0, 0xFFA0),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0100, 0xE01EF),
)
_PROBE_DROPPED = frozenset({"Mn", "Me"})
_SCHEMES = (
    r"https?|ftp|file|mailto|javascript|vbscript|data|tel|sms|skype|callto|intent|wss?|sip|im|xmpp"
)
_LINKISH = re.compile(
    r"://"
    r"|=\?"  # RFC 2047 encoded-word introducer: EmailMessage would decode it into a header
    r"|www\."
    r"|\w@\w"
    rf"|\b(?:{_SCHEMES}):\S"
    r"|(?<!\w)(?:[\w-]+\.)+[^\W\d_]{2,24}(?!\w)"  # domain-shaped token
    r"|(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])"  # dotted quad
)


def _reject() -> PydanticCustomError:
    return PydanticCustomError(_REASON, _MESSAGE)  # fixed text, never the value (R1)


def _is_ignorable(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _IGNORABLE_RANGES)


def _nfkc(value: Any) -> Any:
    """Runs first, so `max_length` is checked on the value that is stored and rendered."""
    return unicodedata.normalize("NFKC", value) if isinstance(value, str) else value


_NFKC_VALIDATOR = BeforeValidator(_nfkc)


def _check_plain_text(value: str) -> str:
    if any(unicodedata.category(ch) in _FORBIDDEN_CATEGORIES or _is_ignorable(ch) for ch in value):
        raise _reject()
    # Probe only: combining marks must not hide a domain from the regex; the value is unchanged.
    probe = "".join(ch for ch in value if unicodedata.category(ch) not in _PROBE_DROPPED)
    if _LINKISH.search(probe.replace("。", ".").casefold()):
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
    _NFKC_VALIDATOR,
    StringConstraints(strip_whitespace=True),
    AfterValidator(_check_plain_text),
    _PlainTextMarker(),
]


def is_plain_text(metadata: Any) -> bool:
    """True when an `Annotated` metadata sequence carries the `PlainText` marker."""
    return any(isinstance(m, _PlainTextMarker) for m in metadata)


def is_own_validator(metadata_item: Any) -> bool:
    """True for the one `BeforeValidator` `PlainText` itself carries."""
    return metadata_item is _NFKC_VALIDATOR
