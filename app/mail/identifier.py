"""`Identifier`: the leaf marker for machine identifiers that are not free text (D10).

An identifier is an ASCII token whose anchored pattern is enforced by pydantic's
`StringConstraints`. Unlike `PlainText` it gets no NFKC and no whitespace stripping, so a near
miss (`" acme"`, a fullwidth letter, a trailing newline) is refused, not repaired.
The pattern and `max_length` are required by the registry walker, not by this module.
Leaf module: stdlib and pydantic only.
"""

from typing import Any

from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticCustomError, core_schema


def _check(value: str) -> str:
    # Fixed message, never the value (R1).
    if not value.isascii() or any(not ch.isprintable() or ch.isspace() for ch in value):
        raise PydanticCustomError("identifier_invalid", "Invalid identifier")
    return value


class _IdentifierMarker:
    """Marks a field as an identifier for the registry and the JSON Schema (`x-identifier`)."""

    def __get_pydantic_core_schema__(
        self, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        """After-mode value check: ASCII, printable, no whitespace.

        The anchored pattern is enforced by pydantic's `StringConstraints` (Rust regex) and by
        the registry walker's pattern-shape refusals, not here."""
        return core_schema.no_info_after_validator_function(_check, handler(source))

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
