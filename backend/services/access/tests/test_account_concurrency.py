from asyncio import Event, create_task, wait_for
from unittest.mock import patch

import grpc
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine

from olympiad_access.api.grpc import serve_access
from olympiad_access.main import app
from olympiad_contracts.access_pb2 import CheckAccessRequest
from olympiad_contracts.access_pb2_grpc import AccessServiceStub


@pytest.mark.asyncio
async def test_check_access_uses_pool_while_account_password_is_hashed(
    admin_account: tuple[str, str], database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    engine = create_async_engine(database_url, pool_size=1, max_overflow=0)
    hashing, release = Event(), Event()

    async def pause_hashing(_password: bytes) -> str:
        hashing.set()
        await release.wait()
        return "test-hash"

    try:
        with patch("olympiad_runtime.app.build_engine", return_value=engine):
            async with (
                app.router.lifespan_context(app),
                serve_access(engine, "127.0.0.1:0") as port,
                grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel,
                AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
            ):
                login, password = admin_account
                signed_in = await client.post(
                    "/auth/login", json={"login": login, "password": password}
                )
                assert signed_in.status_code == 200
                token = signed_in.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}
                roles = await client.get("/roles", headers=headers)
                author = next(role["id"] for role in roles.json() if role["code"] == "author")

                with patch("olympiad_access.services.accounts.hash_password", pause_hashing):
                    pending = create_task(
                        client.post(
                            "/accounts",
                            headers=headers,
                            json={
                                "login": "slow.author",
                                "password": "test-password",
                                "role_id": author,
                            },
                        )
                    )
                    try:
                        await wait_for(hashing.wait(), 2)
                        stub = AccessServiceStub(channel)  # type: ignore[no-untyped-call]
                        reply = await stub.CheckAccess(
                            CheckAccessRequest(session_token=token, operation="tasks:create"),
                            timeout=2,
                        )
                        assert reply.allowed
                        revoked = await client.post("/auth/logout", headers=headers)
                        assert revoked.status_code == 204
                    finally:
                        release.set()
                        response = await pending
                    assert response.status_code == 401
    finally:
        await engine.dispose()
