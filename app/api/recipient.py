"""Strict single recipient for `POST /v1/messages` (R2, M13, D6).

Stricter than `parse_single_recipient`: plain ASCII addr-spec, RFC 5321 length limits, a dotted
LDH domain, no literals. No IDNA codec: a caller sends an `xn--` A-label.
"""

import re

from app.delivery.mail import parse_single_recipient

MAX_ADDRESS = 254
MAX_LOCAL = 64
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def _acceptable(value: str) -> bool:
    if not value.isascii() or len(value) > MAX_ADDRESS or value.count("@") != 1:
        return False
    local, domain = value.split("@")
    if not 1 <= len(local) <= MAX_LOCAL:
        return False
    labels = domain.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        return False
    if labels[-1].isdigit():  # no real TLD is all digits: refuses a bare dotted IPv4 too
        return False
    try:
        return parse_single_recipient(value) == value
    except ValueError:
        return False


def strict_recipient(value: str) -> str:
    """Return `value`, or raise `ValueError("invalid recipient")` without quoting it (R1)."""
    ok = _acceptable(value)
    if not ok:  # raised outside the `except` above: no __context__ that quotes the input
        raise ValueError("invalid recipient")
    return value
