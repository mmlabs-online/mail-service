from dataclasses import fields
from datetime import UTC, datetime, timedelta

import pytest

from app.delivery.status import StatusRecord, StatusStore

T0 = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _rec(mail_id: str, status: str = "queued", created: datetime = T0) -> StatusRecord:
    return StatusRecord(
        id=mail_id,
        type="T",
        app="a",
        status=status,  # type: ignore[arg-type]
        attempts=0,
        last_error_kind=None,
        created_at=created,
        sent_at=None,
    )


def test_record_fields_have_no_recipient() -> None:
    assert {f.name for f in fields(StatusRecord)} == {
        "id",
        "type",
        "app",
        "status",
        "attempts",
        "last_error_kind",
        "created_at",
        "sent_at",
    }


def test_add_get_update() -> None:
    store = StatusStore(now=lambda: T0)
    store.add(_rec("a"))
    assert store.get("a") == _rec("a")
    assert "a" in store
    assert store.update("a", status="sent", attempts=1) is True
    record = store.get("a")
    assert record is not None
    assert (record.status, record.attempts) == ("sent", 1)


def test_add_duplicate_raises() -> None:
    store = StatusStore(now=lambda: T0)
    store.add(_rec("secret-id"))
    with pytest.raises(ValueError, match="duplicate message id") as info:
        store.add(_rec("secret-id"))
    assert "secret-id" not in str(info.value)


def test_update_missing_is_noop() -> None:
    store = StatusStore(now=lambda: T0)
    assert store.update("nope", status="sent") is False
    assert store.get("nope") is None


def test_ttl_prunes_final_on_write() -> None:
    clock = [T0]
    store = StatusStore(now=lambda: clock[0])
    store.add(_rec("old-final", "sent"))
    store.add(_rec("old-queued", "queued"))
    clock[0] = T0 + timedelta(hours=24, seconds=1)
    store.add(_rec("new", "queued", clock[0]))
    assert store.get("old-final") is None
    assert store.get("old-queued") is not None
    assert store.get("new") is not None


def test_cap_evicts_oldest_final_only() -> None:
    store = StatusStore(cap=3, now=lambda: T0)
    for mail_id, status in [("q1", "queued"), ("q2", "queued"), ("s", "sent"), ("f", "failed")]:
        store.add(_rec(mail_id, status))
    assert store.get("s") is None
    assert all(store.get(i) is not None for i in ("q1", "q2", "f"))
    only_queued = StatusStore(cap=2, now=lambda: T0)
    for mail_id in ("a", "b", "c"):
        only_queued.add(_rec(mail_id))
    assert all(only_queued.get(i) is not None for i in ("a", "b", "c"))


def test_defaults() -> None:
    store = StatusStore()
    assert store.ttl == timedelta(hours=24)
    assert store.cap == 10_000
