from os import environ

import grpc
import pytest
from httpx import AsyncClient
from redis.asyncio import Redis

from olympiad_access.api.grpc import serve_access
from olympiad_access.repositories.redis_state import RedisAccessState
from olympiad_contracts.access_pb2 import (
    CheckAccessRequest,
    PermissionDeclaration,
    RegisterPermissionsRequest,
)
from olympiad_contracts.access_pb2_grpc import AccessServiceStub
from olympiad_runtime.repositories.database import build_engine


@pytest.mark.asyncio
async def test_admin_can_create_role_with_no_permissions(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    created = await client.post("/roles", headers=admin_headers, json={"name": "Jury lead"})
    assert created.status_code == 201
    role = created.json()
    assert role["code"].startswith("custom_")
    assert role["name"] == "Jury lead"
    reserved = await client.post(
        "/roles", headers=admin_headers, json={"code": "admin", "name": "Fake admin"}
    )
    assert reserved.status_code == 422
    assert role in (await client.get("/roles", headers=admin_headers)).json()
    permissions = await client.get(f"/roles/{role['id']}/permissions", headers=admin_headers)
    assert permissions.status_code == 200 and permissions.json() == []
    protected = await client.put(
        f"/roles/{role['id']}/permissions/accounts:change_role", headers=admin_headers
    )
    assert protected.status_code == 422
    account = await client.post(
        "/accounts",
        headers=admin_headers,
        json={"login": "jury.lead", "password": "valid-jury-pass", "role_id": role["id"]},
    )
    assert account.status_code == 201
    login = await client.post(
        "/auth/login", json={"login": "jury.lead", "password": "valid-jury-pass"}
    )
    user = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=user)).json()["operations"] == []
    assert (await client.get("/roles/invalid/permissions", headers=user)).status_code == 404
    assert (await client.post("/roles", headers=user, json={"name": "Denied"})).status_code == 404


@pytest.mark.asyncio
async def test_register_grant_and_revoke_with_warm_cache(
    client: AsyncClient,
    admin_headers: dict[str, str],
    database_url: str,
) -> None:
    engine = build_engine(database_url)
    try:
        async with (
            Redis.from_url(environ["ACCESS_REDIS_URL"]) as redis,
            serve_access(
                engine,
                "127.0.0.1:0",
                registration_tokens={"tasks": "test-registry-token"},
                state=RedisAccessState(redis),
            ) as port,
            grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel,
        ):
            stub = AccessServiceStub(channel)  # type: ignore[no-untyped-call]
            declaration = RegisterPermissionsRequest(
                service_code="tasks",
                operations=[PermissionDeclaration(code="tasks:archive", title="Archive tasks")],
            )
            with pytest.raises(grpc.aio.AioRpcError) as rejected:
                await stub.RegisterPermissions(declaration, timeout=3)
            assert rejected.value.code() == grpc.StatusCode.PERMISSION_DENIED
            metadata = (("registration-token", "test-registry-token"),)
            await stub.RegisterPermissions(declaration, metadata=metadata, timeout=3)

            created = await client.post(
                "/roles",
                headers=admin_headers,
                json={"name": "Archivist"},
            )
            assert created.status_code == 201
            role_id = created.json()["id"]
            credentials = {"login": "test.archivist", "password": "valid-archivist-pass"}
            account = await client.post(
                "/accounts",
                headers=admin_headers,
                json={
                    **credentials,
                    "role_id": role_id,
                },
            )
            assert account.status_code == 201
            login = await client.post("/auth/login", json=credentials)
            assert login.status_code == 200
            token = login.json()["access_token"]
            http_headers = {"Authorization": f"Bearer {token}"}
            request = CheckAccessRequest(session_token=token, operation="tasks:archive")
            assert not (await stub.CheckAccess(request, timeout=3)).allowed

            legacy_path = f"/roles/{role_id}/permissions/roles:list"
            assert (await client.put(legacy_path, headers=admin_headers)).status_code == 204
            assert (await client.delete(legacy_path, headers=admin_headers)).status_code == 204

            path = f"/roles/{role_id}/permissions"
            rejected_grant = await client.patch(
                path, headers=admin_headers, json={"grant": ["roles:list", "accounts:create"]}
            )
            assert rejected_grant.status_code == 422
            unknown_grant = await client.patch(
                path, headers=admin_headers, json={"grant": ["roles:list", "tasks:unknown"]}
            )
            assert unknown_grant.status_code == 404
            assert (await client.get(path, headers=admin_headers)).json() == []
            result = await client.patch(
                path, headers=admin_headers, json={"grant": ["roles:list", "tasks:archive"]}
            )
            assert result.status_code == 200 and result.json() == ["roles:list", "tasks:archive"]
            assert (await stub.CheckAccess(request, timeout=3)).allowed
            assert (
                "tasks:archive"
                in (await client.get("/auth/me", headers=http_headers)).json()["operations"]
            )

            result = await client.patch(
                path, headers=admin_headers, json={"revoke": ["roles:list"]}
            )
            assert result.status_code == 200 and result.json() == ["tasks:archive"]
            result = await client.patch(
                path,
                headers=admin_headers,
                json={"grant": ["roles:list"], "revoke": ["tasks:archive"]},
            )
            assert result.status_code == 200 and result.json() == ["roles:list"]
            declaration.operations[0].title = "Archive existing tasks"
            await stub.RegisterPermissions(declaration, metadata=metadata, timeout=3)
            assert not (await stub.CheckAccess(request, timeout=3)).allowed
            assert (await client.get("/auth/me", headers=http_headers)).json()["operations"] == [
                "roles:list"
            ]
            response = await client.get("/permissions", headers=admin_headers)
            assert any(item["title"] == "Archive existing tasks" for item in response.json())
    finally:
        await engine.dispose()
