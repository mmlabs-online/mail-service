import uuid

from httpx import AsyncClient


def _uuid4(value: str) -> bool:
    return uuid.UUID(value).version == 4


async def test_request_id_generated_and_unique(client: AsyncClient) -> None:
    ids = [(await client.get("/health/live")).headers["x-request-id"] for _ in range(2)]
    assert ids[0] != ids[1]
    assert all(_uuid4(i) for i in ids)


async def test_inbound_request_id_ignored(client: AsyncClient) -> None:
    resp = await client.get("/health/live", headers={"X-Request-ID": "req-proxied"})
    echoed = resp.headers["x-request-id"]
    assert echoed != "req-proxied"
    assert _uuid4(echoed)
    assert echoed not in resp.text
