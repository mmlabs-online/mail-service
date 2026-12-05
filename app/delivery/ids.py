"""Message identifiers. Pure helpers, stdlib only."""

import re
import uuid
from email.utils import parseaddr

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+")


def new_message_id() -> str:
    return "msg_" + uuid.uuid4().hex


def msgid_domain(mail_from: str | None) -> str:
    """Domain for `Message-ID`, taken from `MAIL_FROM` (never the container hostname).

    Falls back to `localhost` when `mail_from` is unset or has no valid hostname domain.
    """
    if not mail_from:
        return "localhost"
    address = parseaddr(mail_from)[1]
    domain = address.rsplit("@", 1)[1].lower() if "@" in address else ""
    return domain if _HOST.fullmatch(domain) else "localhost"
