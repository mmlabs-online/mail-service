"""SMTP error classification, ported from org-admin-api `sender.py`.

Kinds carry no SMTP reply text: it echoes the recipient (R1).
"""

import re
import smtplib
import ssl
from typing import Literal

DeliveryErrorKind = Literal["transient", "permanent", "quota", "auth"]


class MailDeliveryError(Exception):
    def __init__(self, kind: DeliveryErrorKind, smtp_code: int | None = None) -> None:
        super().__init__(f"mail delivery failed: {kind}")
        self.kind: DeliveryErrorKind = kind
        self.smtp_code = smtp_code


# Gmail daily sending limit: the enhanced status code must lead the reply (an IP or id containing
# "5.4.5" must not match), and it is only trusted at MAIL FROM or DATA.
_QUOTA_RE = re.compile(rb"\s*5\.4\.5(?=\s|$)")


def _classify_code(code: int, reply: bytes = b"", *, stage_ok: bool = False) -> MailDeliveryError:
    if stage_ok and code == 550 and _QUOTA_RE.match(reply):
        return MailDeliveryError("quota", code)
    if 400 <= code < 500:
        return MailDeliveryError("transient", code)
    return MailDeliveryError("permanent", code)


def classify_smtp_error(exc: BaseException) -> MailDeliveryError:
    if isinstance(exc, smtplib.SMTPNotSupportedError):  # e.g. STARTTLS not offered
        return MailDeliveryError("permanent")
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return MailDeliveryError("auth", exc.smtp_code)
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in exc.recipients.values()]
        return _classify_code(codes[0]) if len(codes) == 1 else MailDeliveryError("permanent")
    if isinstance(exc, smtplib.SMTPResponseException):
        reply = exc.smtp_error if isinstance(exc.smtp_error, bytes) else b""
        stage_ok = isinstance(exc, smtplib.SMTPSenderRefused | smtplib.SMTPDataError)
        return _classify_code(exc.smtp_code, reply, stage_ok=stage_ok)
    if isinstance(exc, ssl.SSLCertVerificationError):
        return MailDeliveryError("permanent")
    if isinstance(exc, smtplib.SMTPServerDisconnected | TimeoutError | OSError):
        return MailDeliveryError("transient")
    return MailDeliveryError("permanent")
