from asyncio import CancelledError, Queue, create_task, gather, get_running_loop, wait_for
from os import environ
from threading import Event
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis
from redis.exceptions import RedisError

from olympiad_access.core.security import hash_token
from olympiad_access.repositories.redis_state import RedisAccessState


@pytest.mark.asyncio
async def test_login_limit_uses_normalized_key(client: AsyncClient, empty_accounts: None) -> None:
    for login in ("missing.login", " MISSING.LOGIN ", "Missing.Login") * 2:
        result = await client.post("/auth/login", json={"login": login, "password": "bad-pass"})
        assert result.status_code == 401
    result = await client.post(
        "/auth/login", json={"login": "MISSING.LOGIN", "password": "bad-pass"}
    )
    assert result.status_code == 429
    assert 0 < int(result.headers["retry-after"]) <= 60


@pytest.mark.asyncio
async def test_fixed_window_expires_even_with_recent_failures(
    client: AsyncClient, empty_accounts: None
) -> None:
    payload = {"login": "window.login", "password": "bad-pass"}
    key = "access:login:attempts:" + hash_token(payload["login"]).hex()
    with patch("olympiad_access.services.auth.verify_password", AsyncMock(return_value=False)):
        async with Redis.from_url(environ["ACCESS_REDIS_URL"]) as redis:
            assert (await client.post("/auth/login", json=payload)).status_code == 401
            assert await redis.expire(key, 5)
            for _ in range(5):
                assert (await client.post("/auth/login", json=payload)).status_code == 401
            limited = await client.post("/auth/login", json=payload)
            assert limited.status_code == 429
            assert 1 <= int(limited.headers["retry-after"]) <= 5
            assert await redis.expire(key, 0)
            for _ in range(6):
                assert (await client.post("/auth/login", json=payload)).status_code == 401
            limited = await client.post("/auth/login", json=payload)
            assert limited.status_code == 429
            assert 5 < int(limited.headers["retry-after"]) <= 60


@pytest.mark.asyncio
async def test_successful_logins_do_not_spend_or_reset_failure_budget(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    login, password = admin_account
    wrong = {"login": login, "password": "other-password"}
    correct = {"login": login, "password": password}

    assert (await client.post("/auth/login", json=wrong)).status_code == 401
    for _ in range(7):
        assert (await client.post("/auth/login", json=correct)).status_code == 200
    for _ in range(5):
        assert (await client.post("/auth/login", json=wrong)).status_code == 401
    assert (await client.post("/auth/login", json=wrong)).status_code == 429


@pytest.mark.asyncio
async def test_successful_password_does_not_issue_session_when_release_fails(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    login, password = admin_account
    with patch.object(Redis, "srem", AsyncMock(side_effect=RedisError("unavailable"))):
        response = await client.post("/auth/login", json={"login": login, "password": password})
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_cancelled_reservation_does_not_spend_failure_budget(client: AsyncClient) -> None:
    resume = get_running_loop().create_future()
    reserved = get_running_loop().create_future()
    reserve = RedisAccessState.reserve_login_attempt

    async def hold_reservation(
        state: RedisAccessState, key: bytes, attempt_id: str, limit: int, window: int
    ) -> int:
        result = await reserve(state, key, attempt_id, limit, window)
        reserved.set_result(None)
        await resume
        return result

    payload = {"login": "cancelled.login", "password": "bad-pass"}
    with patch.object(RedisAccessState, "reserve_login_attempt", hold_reservation):
        pending = create_task(client.post("/auth/login", json=payload))
        await wait_for(reserved, 4)
        pending.cancel()
        with pytest.raises(CancelledError):
            await pending

    for _ in range(6):
        assert (await client.post("/auth/login", json=payload)).status_code == 401
    assert (await client.post("/auth/login", json=payload)).status_code == 429


@pytest.mark.asyncio
async def test_concurrent_requests_share_one_login_window(
    client: AsyncClient, empty_accounts: None
) -> None:
    with patch(
        "olympiad_access.services.auth.verify_password", AsyncMock(return_value=False)
    ) as verify:
        results = []
        for _ in range(3):
            results.extend(
                await gather(
                    *(
                        client.post(
                            "/auth/login", json={"login": "parallel.login", "password": "bad-pass"}
                        )
                        for _ in range(4)
                    )
                )
            )
    assert verify.await_count == 6
    assert [result.status_code for result in results].count(401) == 6
    assert [result.status_code for result in results].count(429) == 6


@pytest.mark.asyncio
async def test_bcrypt_worker_keeps_capacity_after_request_cancellation(
    client: AsyncClient, empty_accounts: None
) -> None:
    loop = get_running_loop()
    arrivals: Queue[None] = Queue()
    release = Event()

    def hold_worker(_password: bytes, _expected: bytes) -> bool:
        loop.call_soon_threadsafe(arrivals.put_nowait, None)
        release.wait(timeout=10)
        return False

    with patch("olympiad_access.core.security.bcrypt.checkpw", hold_worker):
        pending = [
            create_task(
                client.post("/auth/login", json={"login": f"worker.{n}", "password": "bad-pass"})
            )
            for n in range(4)
        ]
        try:
            for _ in pending:
                await wait_for(arrivals.get(), 4)
            pending[0].cancel()
            with pytest.raises(CancelledError):
                await pending[0]
            denied = await client.post(
                "/auth/login", json={"login": "worker.new", "password": "bad-pass"}
            )
            assert denied.status_code == 429
            assert denied.headers["retry-after"] == "1"
        finally:
            release.set()
            await gather(*pending, return_exceptions=True)

        for _ in range(6):
            admitted = await client.post(
                "/auth/login", json={"login": "worker.new", "password": "bad-pass"}
            )
            assert admitted.status_code == 401
