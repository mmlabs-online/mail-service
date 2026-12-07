"""In-memory idempotency store (spec §6.1, §7.2, M8). Lost on restart.

It keeps digests only (R1): the entry key is `HMAC(app NUL key)` and the body is a 32-byte HMAC
fingerprint, both under a per-process random secret, so a memory dump holds no caller string.

Invariant: `get` and `put` are synchronous and the caller does not `await` between them, so two
requests with the same key cannot both enqueue (the event loop never switches in between).
"""

import hmac
import json
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

TTL_SECONDS = 86_400.0
CAP = 100_000


def canonical_json(value: Mapping[str, Any]) -> bytes:
    """Same bytes for the same JSON value, whatever the key order or whitespace of the request."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


class IdempotencyConflict(Exception):
    """The key was seen with a different body; carries the id of the message stored under it."""

    def __init__(self, message_id: str) -> None:
        super().__init__("idempotency key reused with a different body")
        self.message_id = message_id


@dataclass(frozen=True, slots=True)
class _Entry:
    fingerprint: bytes
    message_id: str
    status: str
    created: float


@dataclass(slots=True)
class IdempotencyStore:
    ttl_seconds: float = TTL_SECONDS
    cap: int = CAP
    clock: Callable[[], float] = time.monotonic
    secret: bytes = field(default_factory=lambda: secrets.token_bytes(32), repr=False)
    _entries: OrderedDict[bytes, _Entry] = field(default_factory=OrderedDict, repr=False)

    def __len__(self) -> int:
        return len(self._entries)

    def _digest(self, data: bytes) -> bytes:
        return hmac.new(self.secret, data, sha256).digest()

    def _scope(self, app: str, key: str) -> bytes:
        return self._digest(app.encode() + b"\x00" + key.encode())

    def _prune(self) -> None:
        cutoff = self.clock() - self.ttl_seconds
        # Insertion order is age: a hit never re-inserts.
        while self._entries:
            oldest = next(iter(self._entries.values()))
            if oldest.created > cutoff:
                break
            self._entries.popitem(last=False)

    def get(self, app: str, key: str, canonical: bytes) -> tuple[str, str] | None:
        """The stored `(message_id, status)` for a replay, None for a new key.

        Raises `IdempotencyConflict` (carrying the stored `message_id`) when the key exists with
        a different body. The entry is the caller app's own: the scope includes the app.
        """
        self._prune()
        entry = self._entries.get(self._scope(app, key))
        if entry is None:
            return None
        if not hmac.compare_digest(entry.fingerprint, self._digest(canonical)):
            raise IdempotencyConflict(entry.message_id)
        return entry.message_id, entry.status

    def put(self, app: str, key: str, canonical: bytes, message_id: str, status: str) -> None:
        scope = self._scope(app, key)
        if scope in self._entries:
            raise ValueError("idempotency key already stored")
        self._entries[scope] = _Entry(self._digest(canonical), message_id, status, self.clock())
        self._prune()
        while len(self._entries) > self.cap:
            self._entries.popitem(last=False)
