"""Staging recipient allowlist (D6, R5). Enforced at `submit` and again before every send.

The dispatcher wraps its transport in `AllowlistTransport`, so no unwrapped send path exists.
"""

from app.delivery.mail import OutboundMail
from app.delivery.transports import Transport


def recipient_allowed(to: str, allowlist: frozenset[str]) -> bool:
    """Exact match on the lowercased address. The ASCII check runs first: `lower()` maps the
    Kelvin sign to ASCII `k`. No `+tag` stripping, no wildcard (D6)."""
    return to.isascii() and to.lower() in allowlist


class RecipientNotAllowed(Exception):
    """Not a `MailDeliveryError`: never retried, never classified as a delivery failure."""

    def __init__(self) -> None:
        super().__init__("recipient not allowed")


class AllowlistTransport:
    def __init__(self, inner: Transport, allowlist: frozenset[str]) -> None:
        self._inner = inner
        self._allowlist = allowlist

    async def send(self, mail: OutboundMail) -> None:
        if not recipient_allowed(mail.to, self._allowlist):
            raise RecipientNotAllowed
        await self._inner.send(mail)
