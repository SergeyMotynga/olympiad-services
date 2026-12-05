"""Хранит временные права и счётчики входа в Redis."""

import json

from redis.asyncio import Redis
from redis.exceptions import RedisError

from olympiad_access.exceptions.access import RateLimiterUnavailable

_CLAIM = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count >= tonumber(ARGV[1]) then return 0 end
if redis.call('INCR', KEYS[1]) == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[2])
end
return 1
"""


class RedisAccessState:
    def __init__(self, client: Redis) -> None:
        self.client = client

    async def claim(self, key: bytes, limit: int, window: int) -> bool:
        try:
            admitted = await self.client.eval(  # type: ignore[misc]
                _CLAIM, 1, f"access:login:{key.hex()}", limit, window
            )
        except RedisError as error:
            raise RateLimiterUnavailable() from error
        return isinstance(admitted, int) and admitted == 1

    async def role_permissions(self, role_id: int, revision: int) -> tuple[str, ...] | None:
        try:
            data = await self.client.get(f"access:rbac:{role_id}:{revision}")
            if data is not None:
                values = json.loads(data)
                if isinstance(values, list) and all(isinstance(item, str) for item in values):
                    return tuple(values)
        except (ValueError, RedisError):
            return None
        return None

    async def store_role_permissions(
        self, role_id: int, revision: int, operations: tuple[str, ...]
    ) -> None:
        try:
            await self.client.set(
                f"access:rbac:{role_id}:{revision}", json.dumps(operations), ex=300
            )
        except RedisError:
            return
