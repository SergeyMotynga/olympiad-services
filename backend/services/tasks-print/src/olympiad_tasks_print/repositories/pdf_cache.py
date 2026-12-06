"""Временные копии PDF выданных комплектов."""

from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

_TTL_SECONDS = 600


def _pdf_key(set_id: UUID) -> str:
    return f"tasks-print:pdf:v1:{set_id}"


class RedisPdfCache:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def get(self, set_id: UUID) -> bytes | None:
        try:
            value = await self.redis.get(_pdf_key(set_id))
        except RedisError:
            return None
        return value if isinstance(value, bytes) else None

    async def store(self, set_id: UUID, pdf: bytes) -> None:
        try:
            await self.redis.set(_pdf_key(set_id), pdf, ex=_TTL_SECONDS)
        except RedisError:
            return
