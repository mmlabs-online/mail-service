"""The only place an `EmailMessage` is built (R4): UTF-8, and CR/LF in a header is refused."""

from email.message import EmailMessage
from email.policy import SMTP

from app.mail.types import RenderedMail


def build_email(rendered: RenderedMail, *, to: str) -> EmailMessage:
    """multipart/alternative (text, then html). No From/Date/Message-ID: the transport sets them.

    Raises `ValueError` (never naming the address) on CR/LF or not exactly one recipient.
    """
    msg = EmailMessage(policy=SMTP)
    try:
        msg["To"] = to
        if len(msg["To"].addresses) != 1:
            raise ValueError("exactly one recipient")
    except ValueError:
        raise ValueError("invalid recipient") from None
    msg["Subject"] = rendered.subject
    msg.set_content(rendered.text, charset="utf-8", cte="quoted-printable")
    msg.add_alternative(rendered.html, subtype="html", charset="utf-8", cte="quoted-printable")
    return msg
