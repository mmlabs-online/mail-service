"""Type-name prefix -> org-admin-api app key (spec section 5). Leaf module: no imports of Jinja."""

from collections.abc import Mapping
from typing import Final

APP_PREFIXES: Final[Mapping[str, str]] = {
    "IDENTITY": "admin",
    "CALECHIP": "calechip",
    "SIMAP": "simap",
}
APP_KEYS: Final[frozenset[str]] = frozenset(APP_PREFIXES.values())
