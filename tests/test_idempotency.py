import hashlib

import pytest

from app.core.idempotency import IdempotencyConflict, IdempotencyStore, canonical_json

KEY = "key-SentinelKq7"
APP_SENTINEL = "simap"
TO_SENTINEL = "SentinelTo9@example.com"
DATA_SENTINEL = "SentinelData5"


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _canon(**fields: object) -> bytes:
    return canonical_json({"type": "T", "to": TO_SENTINEL, "locale": None, "data": fields})


def test_canonical_json_order_and_whitespace_insensitive() -> None:
    assert canonical_json({"b": 1, "a": {"y": 2, "x": [1, 2]}}) == canonical_json(
        {"a": {"x": [1, 2], "y": 2}, "b": 1}
    )
    assert canonical_json({"a": 1}) == b'{"a":1}'


def test_canonical_json_ascii_and_vietnamese() -> None:
    assert canonical_json({"n": "Nguyễn"}).isascii()
    nfc = canonical_json({"n": "é"})
    nfd = canonical_json({"n": "é"})
    assert nfc != nfd


def test_canonical_json_nan_refused() -> None:
    with pytest.raises(ValueError):
        canonical_json({"n": float("nan")})


def test_get_miss_then_put_then_replay() -> None:
    store = IdempotencyStore()
    canon = _canon(a=1)
    assert store.get("simap", KEY, canon) is None
    store.put("simap", KEY, canon, "msg_1", "queued")
    assert store.get("simap", KEY, canon) == ("msg_1", "queued")
    assert len(store) == 1


def test_conflict_raises() -> None:
    store = IdempotencyStore()
    store.put("simap", KEY, _canon(a=1), "msg_1", "queued")
    with pytest.raises(IdempotencyConflict) as exc:
        store.get("simap", KEY, _canon(a=2))
    assert exc.value.message_id == "msg_1"


def test_conflict_carries_own_app_id() -> None:
    store = IdempotencyStore()
    store.put("simap", KEY, _canon(a=1), "msg_1", "queued")
    store.put("calechip", KEY, _canon(a=2), "msg_2", "queued")
    with pytest.raises(IdempotencyConflict) as calechip:
        store.get("calechip", KEY, _canon(a=3))
    with pytest.raises(IdempotencyConflict) as simap:
        store.get("simap", KEY, _canon(a=3))
    assert (calechip.value.message_id, simap.value.message_id) == ("msg_2", "msg_1")


def test_scope_per_app() -> None:
    store = IdempotencyStore()
    store.put("simap", KEY, _canon(a=1), "msg_1", "queued")
    assert store.get("calechip", KEY, _canon(a=2)) is None
    store.put("calechip", KEY, _canon(a=2), "msg_2", "queued")
    assert store.get("simap", KEY, _canon(a=1)) == ("msg_1", "queued")
    assert store.get("calechip", KEY, _canon(a=2)) == ("msg_2", "queued")


def test_key_case_sensitive() -> None:
    store = IdempotencyStore()
    store.put("simap", "AbC", _canon(), "msg_1", "queued")
    assert store.get("simap", "abc", _canon()) is None


def test_ttl_boundary() -> None:
    clock = Clock()
    store = IdempotencyStore(clock=clock)
    store.put("simap", KEY, _canon(), "msg_1", "queued")
    clock.t += 86_400.0 - 0.001
    assert store.get("simap", KEY, _canon()) is not None
    clock.t += 0.001  # exactly the TTL: expired
    assert store.get("simap", KEY, _canon()) is None
    assert len(store) == 0
    store.put("simap", KEY, _canon(), "msg_2", "queued")  # the key is free again


def test_cap_evicts_oldest() -> None:
    store = IdempotencyStore(cap=3)
    for i in range(4):
        store.put("simap", f"k{i}", _canon(), f"msg_{i}", "queued")
    assert len(store) == 3
    assert store.get("simap", "k0", _canon()) is None
    for i in (1, 2, 3):
        assert store.get("simap", f"k{i}", _canon()) == (f"msg_{i}", "queued")


def test_put_existing_raises() -> None:
    store = IdempotencyStore()
    store.put("simap", KEY, _canon(), "msg_1", "queued")
    with pytest.raises(ValueError):
        store.put("simap", KEY, _canon(), "msg_2", "queued")
    assert store.get("simap", KEY, _canon()) == ("msg_1", "queued")


def test_store_holds_no_caller_strings() -> None:
    store = IdempotencyStore()
    store.put("simap", KEY, _canon(note=DATA_SENTINEL), "msg_1", "queued")
    (key,) = store._entries
    (entry,) = store._entries.values()
    assert len(key) == 32
    assert len(entry.fingerprint) == 32
    dump = (
        repr(store)
        + repr(key)
        + repr(entry)
        + repr(vars(entry) if hasattr(entry, "__dict__") else "")
    )
    blobs = [key, entry.fingerprint, entry.message_id.encode(), dump.encode()]
    for needle in (KEY, APP_SENTINEL + "\x00", TO_SENTINEL, DATA_SENTINEL, "SentinelTo9"):
        assert not any(needle.encode() in blob for blob in blobs), needle
    assert store.secret.hex() not in repr(store)


def test_hmac_not_plain_sha256() -> None:
    store = IdempotencyStore()
    canon = _canon(a=1)
    store.put("simap", KEY, canon, "msg_1", "queued")
    (key,) = store._entries
    (entry,) = store._entries.values()
    assert entry.fingerprint != hashlib.sha256(canon).digest()
    assert key != hashlib.sha256(b"simap\x00" + KEY.encode()).digest()


def test_secret_per_instance() -> None:
    a, b = IdempotencyStore(), IdempotencyStore()
    a.put("simap", KEY, _canon(), "msg_1", "queued")
    b.put("simap", KEY, _canon(), "msg_1", "queued")
    assert next(iter(a._entries)) != next(iter(b._entries))
    assert (
        next(iter(a._entries.values())).fingerprint != next(iter(b._entries.values())).fingerprint
    )
