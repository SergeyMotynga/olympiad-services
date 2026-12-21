import pytest
from httpx import AsyncClient
from sqlalchemy import Engine, text

pytestmark = pytest.mark.asyncio


async def test_login_readiness(client: AsyncClient) -> None:
    assert (await client.get("/live")).status_code == 200
    assert (await client.get("/ready/login")).status_code == 200


def run_job(*args: str) -> str:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "olympiad_access.maintenance", *args], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


async def test_purge_in_batches_preserves_recent_and_live(
    client: AsyncClient, admin_headers: dict[str, str], test_database: Engine
) -> None:
    with test_database.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO sessions (account_id,token_hash,created_at,expires_at)
            SELECT accounts.id,sha256(n::text::bytea),now()-interval '10 days',
                CASE WHEN n<=501 THEN now()-interval '2 days' ELSE now()-interval '1 hour' END
            FROM accounts CROSS JOIN generate_series(1,502) n
        """)
        )
    assert run_job("purge-sessions") == "500"
    assert run_job("purge-sessions") == "1"
    assert run_job("purge-sessions") == "0"
    assert (await client.get("/auth/me", headers=admin_headers)).status_code == 200
    with test_database.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM sessions")) == 2


async def test_retire_permission_invalidates_cached_grants(
    client: AsyncClient, admin_headers: dict[str, str], test_database: Engine
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from olympiad_access.main import app
    from olympiad_access.wiring import build_registration
    from olympiad_contracts.permissions import Operation

    async def register() -> None:
        async with AsyncSession(app.state.database) as session:
            await build_registration(session).register(
                "legacy", [Operation("legacy:read", "Чтение")]
            )

    async def operations() -> list[str]:
        return list((await client.get("/auth/me", headers=admin_headers)).json()["operations"])

    await register()
    assert "legacy:read" in await operations()
    assert run_job("retire-permission", "legacy", "legacy:read") == "1"
    await register()
    assert "legacy:read" not in await operations()
    assert "tasks:list" in await operations()


async def test_login_readiness_requires_writable_limiter(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from redis.asyncio import Redis
    from redis.exceptions import ReadOnlyError

    async def readonly(*args: object, **kwargs: object) -> None:
        raise ReadOnlyError()

    monkeypatch.setattr(Redis, "eval", readonly)
    assert (await client.get("/ready/login")).status_code == 503
    assert (await client.get("/ready")).status_code == 200
