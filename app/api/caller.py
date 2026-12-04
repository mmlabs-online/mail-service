"""Who is calling. Test-only stub, removed by MAIL-006 (D4)."""

from dataclasses import dataclass

from fastapi import Request

from app.core.config import Settings
from app.core.errors import UnauthorizedError
from app.mail.apps import APP_KEYS

STUB_ENVS = frozenset({"local", "test"})


@dataclass(frozen=True, slots=True)
class Caller:
    app_key: str  # an org-admin-api app key, e.g. "simap"


def _unauthorized() -> UnauthorizedError:
    """One body for every refusal (missing, unknown, wrong env): nothing to tell them apart."""
    return UnauthorizedError("Unauthorized", headers={"WWW-Authenticate": "Bearer"})


async def get_caller(request: Request) -> Caller:
    """The stub reads `X-Mail-App` in local/test only; staging and production refuse everyone.

    The header is read from `request.headers` (not declared), so it is not in OpenAPI and a
    missing header is 401, not 422. The value is matched exactly and never logged or echoed.
    """
    settings: Settings = request.app.state.settings
    if settings.app_env not in STUB_ENVS:
        raise _unauthorized()
    key = request.headers.get("x-mail-app")
    if key not in APP_KEYS:
        raise _unauthorized()
    return Caller(app_key=key)
