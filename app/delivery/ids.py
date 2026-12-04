"""Message identifiers. Pure helpers, stdlib only."""

import uuid


def new_message_id() -> str:
    return "msg_" + uuid.uuid4().hex


def msgid_domain(mail_from: str | None) -> str:
    """Domain for `Message-ID`, taken from `MAIL_FROM` (never the container hostname).

    Falls back to `localhost` when `mail_from` is unset or has no usable ASCII domain.
    """
    if not mail_from or "@" not in mail_from:
        return "localhost"
    domain = mail_from.rsplit("@", 1)[1].lower()
    if not domain or not domain.isascii() or any(c in "<>" or c.isspace() for c in domain):
        return "localhost"
    return domain
