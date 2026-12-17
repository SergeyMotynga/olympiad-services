from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError


@pytest.mark.asyncio
async def test_compiled_pdf_uses_redis_with_ttl_and_recovers_after_eviction(
    redis_client: tuple[AsyncClient, Redis],
) -> None:
    client, cache = redis_client
    headers = {"Authorization": "Bearer admin"}
    task = await client.post("/tasks", headers=headers, json={"statement": "Задача", "answer": "1"})
    assert task.status_code == 201
    issued = await client.post(
        "/print-sets",
        headers=headers,
        json={"team_number": 2, "format": "standard", "task_ids": [task.json()["id"]]},
    )
    assert issued.status_code == 201
    location = issued.headers["location"]
    key = f"tasks-print:pdf:v1:{UUID(location.split('/')[-1])}"
    try:
        assert await cache.get(key) == issued.content
        assert 0 < await cache.ttl(key) <= 600
        await cache.delete(key)
        reprinted = await client.get(f"{location}/pdf", headers=headers)
        assert reprinted.status_code == 200
        assert reprinted.headers["cache-control"] == "no-store"
        assert reprinted.content == issued.content
        assert await cache.get(key) == reprinted.content
        with (
            patch.object(Redis, "get", AsyncMock(side_effect=RedisConnectionError())),
            patch.object(Redis, "set", AsyncMock(side_effect=RedisConnectionError())),
        ):
            without_redis = await client.get(f"{location}/pdf", headers=headers)
            assert without_redis.status_code == 200
            assert without_redis.content == issued.content
    finally:
        await cache.delete(key)
