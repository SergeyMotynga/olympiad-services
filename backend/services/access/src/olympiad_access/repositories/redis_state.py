"""Хранит временные права и счётчики входа в Redis."""

import json

from redis.asyncio import Redis
from redis.exceptions import RedisError

from olympiad_access.exceptions.access import RateLimiterUnavailable

_RESERVE_LOGIN_ATTEMPT = """
local count = redis.call('SCARD', KEYS[1])
if count >= tonumber(ARGV[2]) then
    return math.max(1, math.ceil(redis.call('PTTL', KEYS[1]) / 1000))
end
redis.call('SADD', KEYS[1], ARGV[1])
if count == 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[3])
end
return 0
"""


def _login_attempts_key(key: bytes) -> str:
    return f"access:login:attempts:{key.hex()}"


class RedisAccessState:
    def __init__(self, client: Redis) -> None:
        self.client = client

    async def reserve_login_attempt(
        self, key: bytes, attempt_id: str, limit: int, window: int
    ) -> int:
        try:
            retry_after = await self.client.eval(  # type: ignore[misc]
                _RESERVE_LOGIN_ATTEMPT,
                1,
                _login_attempts_key(key),
                attempt_id,
                limit,
                window,
            )
        except RedisError as error:
            raise RateLimiterUnavailable() from error
        if not isinstance(retry_after, int):
            raise RateLimiterUnavailable()
        return retry_after

    async def release_login_attempt(self, key: bytes, attempt_id: str) -> None:
        try:
            await self.client.srem(_login_attempts_key(key), attempt_id)  # type: ignore[misc]
        except RedisError as error:
            raise RateLimiterUnavailable() from error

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

    async def login_ready(self) -> bool:
        try:
            return await self.reserve_login_attempt(b"readiness", "probe", 2, 5) == 0
        except (RateLimiterUnavailable, OSError):
            return False
