"""`Identifier`: the leaf marker for machine identifiers that are not free text (D10).

An identifier is an ASCII token checked by an anchored full-match pattern. Unlike `PlainText`
it gets no NFKC and no whitespace stripping, so a near miss (`" acme"`, a fullwidth letter, a
trailing newline) is refused, not repaired. The pattern and `max_length` are required by the
registry walker, not by this module. Leaf module: stdlib and pydantic only.
"""

from typing import Any

from pydantic import GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema


class _IdentifierMarker:
    """Marks a field as an identifier for the registry and the JSON Schema (`x-identifier`)."""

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
