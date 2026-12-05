from asyncio import CancelledError, Queue, create_task, gather, get_running_loop, wait_for
from datetime import datetime, timedelta
from threading import Event
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_login_limit_uses_normalized_key_and_expires(
    client: AsyncClient, empty_accounts: None
) -> None:
    with patch("olympiad_access.services.auth.datetime", wraps=datetime) as clock:
        now = datetime.fromisoformat("2026-01-01T10:00:00+00:00")
        clock.now.return_value = now
        for login in ("missing.login", " MISSING.LOGIN ", "Missing.Login") * 2:
            result = await client.post("/auth/login", json={"login": login, "password": "bad-pass"})
            assert result.status_code == 401
        result = await client.post(
            "/auth/login", json={"login": "MISSING.LOGIN", "password": "bad-pass"}
        )
        assert result.status_code == 429
        assert result.headers["retry-after"] == "60"
        clock.now.return_value = now + timedelta(seconds=60)
        retry = await client.post(
            "/auth/login", json={"login": "missing.login", "password": "bad-pass"}
        )
        assert retry.status_code == 401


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
