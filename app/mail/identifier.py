"""`Identifier`: the leaf marker for machine identifiers that are not free text (D10).

An identifier is an ASCII token checked by an anchored full-match pattern. Unlike `PlainText`
it gets no NFKC and no whitespace stripping, so a near miss (`" acme"`, a fullwidth letter, a
trailing newline) is refused, not repaired. The pattern and `max_length` are required by the
registry walker, not by this module. Leaf module: stdlib and pydantic only.
"""

import re
from collections.abc import Callable
from typing import Any

from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema


def _make_check(pattern: str | None) -> Callable[[str], str]:
    def check(value: str) -> str:
        # Fixed message, never the value (R1).
        bad = (
            not value.isascii()
            or any(not ch.isprintable() or ch.isspace() for ch in value)
            or (pattern is not None and re.fullmatch(pattern, value) is None)
        )
        if bad:
            raise PydanticCustomError("identifier_invalid", "Invalid identifier")
        return value

    return check


class _IdentifierMarker:
    """Marks a field as an identifier for the registry and the JSON Schema (`x-identifier`)."""

    def __get_pydantic_core_schema__(
        self, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        """After-mode value check: ASCII, printable, no whitespace, and a second full match.

        The pattern is read from the string schema built so far (the walker requires it)."""
        schema = handler(source)
        pattern = schema.get("pattern") if schema.get("type") == "str" else None
        return core_schema.no_info_after_validator_function(
            _make_check(pattern if isinstance(pattern, str) else None), schema
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        json_schema = handler(schema)
        json_schema["x-identifier"] = True
        return json_schema


IDENTIFIER = _IdentifierMarker()


def is_identifier(metadata: Any) -> bool:
    """True when an `Annotated` metadata sequence carries the `Identifier` marker."""
    return any(isinstance(m, _IdentifierMarker) for m in metadata)
