"""Cross-ticket contract: what the renderer hands to the queue (MAIL-003/004)."""

from dataclasses import dataclass, field
from enum import StrEnum


class Priority(StrEnum):
    HIGH = "high"
    NORMAL = "normal"


@dataclass(frozen=True, slots=True)
class RenderedMail:
    type: str  # e.g. "SIMAP_DEVICE_ASSIGN"
    app: str  # owner app key, e.g. "simap"
    priority: Priority
    subject: str = field(repr=False)  # one line, already whitespace-collapsed
    html: str = field(repr=False)
    text: str = field(repr=False)
