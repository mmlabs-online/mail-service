"""The only place an `EmailMessage` is built (R4): UTF-8, and CR/LF in a header is refused."""

from email.message import EmailMessage
from email.policy import SMTP

from app.mail.types import RenderedMail


def build_email(rendered: RenderedMail, *, to: str) -> EmailMessage:
    """multipart/alternative (text, then html); html becomes multipart/related with inline parts.

    No From/Date/Message-ID: the transport sets them.

    Raises `ValueError` (never naming the address) unless `to` is exactly one plain address.
    """
    msg = EmailMessage(policy=SMTP)
    try:
        msg["To"] = to
        header = msg["To"]
        addrs = header.addresses
        if (
            len(addrs) != 1
            or header.defects
            or addrs[0].display_name
            or not addrs[0].username
            or not addrs[0].domain
            or not addrs[0].addr_spec.isprintable()
            or to != addrs[0].addr_spec
        ):
            raise ValueError("invalid recipient")
    except (ValueError, IndexError):
        raise ValueError("invalid recipient") from None
    msg["Subject"] = rendered.subject
    msg.set_content(rendered.text, charset="utf-8", cte="quoted-printable")
    msg.add_alternative(rendered.html, subtype="html", charset="utf-8", cte="quoted-printable")
    if rendered.inline:
        html_part = msg.get_body(preferencelist=("html",))
        if html_part is None:  # unreachable: the HTML alternative was just added
            raise RuntimeError("html part missing")
        for part in rendered.inline:
            html_part.add_related(
                part.data, maintype=part.maintype, subtype=part.subtype, cid=f"<{part.cid}>"
            )
    return msg
