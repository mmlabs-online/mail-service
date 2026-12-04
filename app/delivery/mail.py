"""The unit a transport sends. One recipient only (R2), enforced at construction."""

from dataclasses import dataclass, field
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Literal, get_args

Priority = Literal["high", "normal"]

_FORBIDDEN = set("\r\n,;<>")


def parse_single_recipient(value: str) -> str:
    """Return the one addr-spec in `value` or raise `ValueError("invalid recipient")`.

    The stdlib error text quotes its input, so it is never chained (R1).
    """
    valid = False
    addr_spec = ""
    if value and not any(c in _FORBIDDEN or c.isspace() for c in value):
        try:
            addr = Address(addr_spec=value)
            valid = bool(addr.username and addr.domain)
            addr_spec = addr.addr_spec
        except Exception:  # mapped below, outside the handler
            valid = False
    if not valid:
        raise ValueError("invalid recipient")
    return addr_spec


@dataclass(frozen=True)
class OutboundMail:
    id: str
    type: str
    app: str
    priority: Priority
    # `to` and `message` hold personal data. Never pass this through `dataclasses.asdict` or
    # logs: `repr=False` does not hide fields there.
    to: str = field(repr=False)
    message: EmailMessage = field(repr=False)

    def __post_init__(self) -> None:
        if self.priority not in get_args(Priority):
            raise ValueError("invalid priority")
        object.__setattr__(self, "to", parse_single_recipient(self.to))
