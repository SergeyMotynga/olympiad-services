from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_cabinet_restores_session_from_cookie(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    login, password = admin_account
    headers = {"X-Olympiad-Cabinet": "1"}
    issued = await client.post(
        "/auth/login", json={"login": login, "password": password}, headers=headers
    )
    assert issued.status_code == 200
    assert "httponly" in issued.headers["set-cookie"].lower()

    current = await client.get("/auth/me", headers=headers)
    assert current.status_code == 200
    assert current.json()["login"] == login
    assert current.json()["expires_at"] == issued.json()["expires_at"]
    assert (await client.post("/auth/logout")).status_code == 401
    assert (await client.post("/auth/logout", headers=headers)).status_code == 204
    assert (await client.get("/auth/me", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_material_pages_require_their_own_permission(
    client: AsyncClient, admin_headers: dict[str, str], role_ids: dict[str, int]
) -> None:
    credentials = {"login": "cabinet.author", "password": "for-cabinet-test"}
    created = await client.post(
        "/accounts", headers=admin_headers, json={**credentials, "role_id": role_ids["author"]}
    )
    assert created.status_code == 201
    prefix = "/internal/page-access/"
    assert (await client.get(prefix + "catalog")).status_code == 401
    login = await client.post("/auth/login", headers={"X-Olympiad-Cabinet": "1"}, json=credentials)
    assert login.status_code == 200
    assert (await client.get(prefix + "catalog")).status_code == 204
    assert (await client.get(prefix + "print")).status_code == 403
    assert (await client.get(prefix + "intake")).status_code == 403
    assert (await client.get(prefix + "unknown")).status_code == 404


@pytest.mark.asyncio
async def test_login_validation_exposes_only_error_details(client: AsyncClient) -> None:
    response = await client.post("/auth/login", json={})

    assert response.status_code == 422
    errors = response.json()["detail"]
    assert {tuple(error["loc"]) for error in errors} == {("body", "login"), ("body", "password")}
    assert all(set(error) == {"loc", "type", "msg"} for error in errors)


@pytest.mark.asyncio
async def test_login_creates_an_independent_week_long_session(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    login, password = admin_account
    before = datetime.now(UTC)
    first = await client.post(
        "/auth/login", json={"login": f" {login.upper()} ", "password": password}
    )
    second = await client.post("/auth/login", json={"login": login, "password": password})

    assert first.status_code == second.status_code == 200
    assert first.json()["access_token"] != second.json()["access_token"]
    assert first.json()["token_type"] == "bearer"
    expires_at = datetime.fromisoformat(first.json()["expires_at"])
    assert before + timedelta(days=7) <= expires_at <= datetime.now(UTC) + timedelta(days=7)


@pytest.mark.asyncio
async def test_logout_revokes_only_the_current_session(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    credentials = dict(zip(("login", "password"), admin_account, strict=True))
    first = (await client.post("/auth/login", json=credentials)).json()["access_token"]
    second = (await client.post("/auth/login", json=credentials)).json()["access_token"]
    first_headers = {"Authorization": f"Bearer {first}"}

    assert (await client.post("/auth/logout", headers=first_headers)).status_code == 204
    assert (await client.post("/auth/logout", headers=first_headers)).status_code == 401
    assert (
        await client.post("/auth/logout", headers={"Authorization": f"Bearer {second}"})
    ).status_code == 204


@pytest.mark.asyncio
async def test_wrong_password_and_missing_login_have_same_error(
    client: AsyncClient, admin_account: tuple[str, str]
) -> None:
    login, _ = admin_account
    wrong_password = await client.post(
        "/auth/login", json={"login": login, "password": "wrong-password"}
    )
    missing_login = await client.post(
        "/auth/login", json={"login": "missing.login", "password": "wrong-password"}
    )

    assert wrong_password.status_code == missing_login.status_code == 401
    assert wrong_password.json() == missing_login.json()
    assert wrong_password.headers["www-authenticate"] == "Bearer"
