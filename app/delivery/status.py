"""In-memory message status store (spec §6.2, §7.2). Lost on restart.

A record holds no recipient, subject, body or SMTP reply text: only id, type, app,
timestamps, attempts and the error kind.
"""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.delivery.errors import DeliveryErrorKind

MailStatus = Literal["queued", "sent", "failed", "dropped", "suppressed"]
ErrorKind = DeliveryErrorKind | Literal["internal"]
FINAL_STATES: frozenset[str] = frozenset({"sent", "failed", "dropped", "suppressed"})


@dataclass(frozen=True, slots=True)
class StatusRecord:
    id: str
    type: str
    app: str
    status: MailStatus
    attempts: int
    last_error_kind: ErrorKind | None
    created_at: datetime
    sent_at: datetime | None


class StatusStore:
    """Insertion order is age. Only final records are ever evicted (TTL, then the cap), so the
    cap can be exceeded by the number of live (`queued`) records."""

    def __init__(
        self,
        *,
        ttl: timedelta = timedelta(hours=24),
        cap: int = 10_000,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.ttl = ttl
        self.cap = cap
        self._now = now
        self._records: OrderedDict[str, StatusRecord] = OrderedDict()

    def __contains__(self, mail_id: object) -> bool:
        return mail_id in self._records

    def get(self, mail_id: str) -> StatusRecord | None:
        return self._records.get(mail_id)

    def add(self, record: StatusRecord) -> None:
        if record.id in self._records:
            raise ValueError("duplicate message id")
        self._records[record.id] = record
        self._prune()

    def update(self, mail_id: str, **changes: Any) -> bool:
        record = self._records.get(mail_id)
        if record is None:
            return False
        self._records[mail_id] = replace(record, **changes)
        self._prune()
        return True

    def _prune(self) -> None:
        cutoff = self._now() - self.ttl
        for key, record in list(self._records.items()):
            if record.created_at >= cutoff:
                break  # everything after is newer
            if record.status in FINAL_STATES:
                del self._records[key]
        if len(self._records) > self.cap:
            for key, record in list(self._records.items()):
                if record.status in FINAL_STATES:
                    del self._records[key]
                    if len(self._records) <= self.cap:
                        break
