"""Identity mail types for org-admin-api (`IDENTITY_*`, MAIL-008): verify, reset, invitation."""

import re
from functools import partial
from typing import Annotated, Any, Final
from urllib.parse import urlsplit

from pydantic import AfterValidator, Field, HttpUrl
from pydantic_core import PydanticCustomError

from app.mail.text import PlainText
from app.mail.types import Priority
from app.registry.model import MailData, MailType

_TOKEN_FRAGMENT: Final = re.compile(r"token=[A-Za-z0-9_-]{43}")  # secrets.token_urlsafe(32)


def _checked_link(url: HttpUrl, path: str) -> HttpUrl:
    """One fixed path, no query or userinfo, fragment exactly `token=<43 base64url chars>`.

    The origin is checked separately against the app's allowed origins (D9).
    """
    base, sep, fragment = str(url).partition("#")
    parts = urlsplit(base)
    if (
        not sep
        or not _TOKEN_FRAGMENT.fullmatch(fragment)
        or "?" in base
        or parts.path != path
        or parts.username is not None
        or parts.password is not None
    ):
        raise PydanticCustomError("token_link_invalid", "Not a valid token link for this mail type")
    return url  # fixed text above, never the value (R1)


def _token_link(path: str) -> Any:
    return Annotated[
        HttpUrl,
        AfterValidator(partial(_checked_link, path=path)),
        Field(repr=False, description=f"Link to <origin>{path}#token=<43 base64url characters>."),
    ]


class VerifyEmailData(MailData):
    link: _token_link("/verify-email")  # type: ignore[valid-type]


class PasswordResetData(MailData):
    link: _token_link("/reset-password")  # type: ignore[valid-type]


class OrgInvitationData(MailData):
    link: _token_link("/accept-invitation")  # type: ignore[valid-type]
    app_name: PlainText = Field(min_length=1, max_length=100)
    org_name: PlainText | None = Field(default=None, min_length=1, max_length=100)


# Subjects are constants: no data value may reach a header (R1/R4).
TYPES: Final = (
    MailType(
        name="IDENTITY_VERIFY_EMAIL",
        app="admin",
        data=VerifyEmailData,
        template="identity/verify_email",
        layout="mmlabs",
        subject="Verify your mmlabs email",
        link_fields=("link",),
        priority=Priority.HIGH,
    ),
    MailType(
        name="IDENTITY_PASSWORD_RESET",
        app="admin",
        data=PasswordResetData,
        template="identity/password_reset",
        layout="mmlabs",
        subject="Reset your mmlabs password",
        link_fields=("link",),
        priority=Priority.HIGH,
    ),
    MailType(
        name="IDENTITY_ORG_INVITATION",
        app="admin",
        data=OrgInvitationData,
        template="identity/org_invitation",
        layout="mmlabs",
        subject="You're invited to an organization",
        link_fields=("link",),
        priority=Priority.HIGH,
    ),
)
