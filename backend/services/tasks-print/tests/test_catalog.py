from uuid import uuid4

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_author_saves_task_with_latex(client: AsyncClient) -> None:
    headers = {"Authorization": "Bearer author"}
    task = {"statement": "Найди $x$ из $x^2=2$.", "answer": r"$x=\pm\sqrt{2}$"}

    created = await client.post("/tasks", headers=headers, json=task)

    assert created.status_code == 201
    assert created.json()["statement"] == task["statement"]
    assert created.json()["answer"] == task["answer"]
    assert created.json()["author_id"] == "b70b6612-c57d-4710-a0cf-3534e8caddbc"


@pytest.mark.asyncio
async def test_catalog_supports_shared_editing_and_soft_deletion(client: AsyncClient) -> None:
    author = {"Authorization": "Bearer author"}
    second_author = {"Authorization": "Bearer second-author"}
    created = await client.post(
        "/tasks", headers=author, json={"statement": "Условие", "answer": "2"}
    )
    assert created.status_code == 201
    task_id = created.json()["id"]
    path = f"/tasks/{task_id}"

    updated = await client.patch(path, headers=second_author, json={"answer": "$3$"})
    assert updated.status_code == 200
    assert updated.json()["id"] == task_id
    assert updated.json()["statement"] == "Условие"
    assert updated.json()["author_id"] == created.json()["author_id"]
    assert (await client.get(path, headers=author)).json()["answer"] == "$3$"
    assert [task["id"] for task in (await client.get("/tasks", headers=author)).json()] == [task_id]

    assert (await client.delete(path, headers=author)).status_code == 204
    assert (await client.get("/tasks", headers=author)).json() == []

    deleted = await client.get(path, headers=author)
    assert deleted.status_code == 410
    assert deleted.json() == {"detail": "Задача удалена."}


@pytest.mark.asyncio
async def test_denial_and_outage_do_not_save_tasks(client: AsyncClient) -> None:
    payload = {"statement": "Условие", "answer": "2"}
    representative = {"Authorization": "Bearer representative"}
    author = {"Authorization": "Bearer author"}
    assert (await client.post("/tasks", json=payload)).status_code == 401
    rejected = await client.post("/tasks", headers=representative, json=payload)
    assert rejected.status_code == 404
    assert rejected.json() == {"detail": "Not Found"}
    unavailable = {"Authorization": "Bearer unavailable"}
    assert (await client.post("/tasks", headers=unavailable, json=payload)).status_code == 503
    assert (await client.get("/tasks", headers=author)).json() == []


@pytest.mark.asyncio
async def test_invalid_protected_request_discloses_validation_only_to_authorized_users(
    client: AsyncClient,
) -> None:
    forbidden = {"Authorization": "Bearer representative"}
    author = {"Authorization": "Bearer author"}
    hidden = await client.patch("/tasks/invalid-id", headers=forbidden, json={})
    missing = await client.get(f"/tasks/{uuid4()}", headers=author)
    unknown = await client.get("/unknown")
    assert hidden.status_code == missing.status_code == unknown.status_code == 404
    assert hidden.json() == missing.json() == unknown.json()
    assert hidden.headers["cache-control"] == missing.headers["cache-control"] == "no-store"
    assert unknown.headers["cache-control"] == "no-store"
    assert (await client.patch("/tasks/invalid-id", headers=author, json={})).status_code == 422
    offline = {"Authorization": "Bearer unavailable"}
    assert (await client.patch("/tasks/invalid-id", headers=offline, json={})).status_code == 503
    unauthenticated = await client.post(
        "/tasks", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert unauthenticated.status_code == 401
    invalid_encoding = await client.post(
        "/tasks", headers={**forbidden, "Content-Type": "application/json"}, content=b"\xff"
    )
    assert invalid_encoding.status_code == 404
    assert invalid_encoding.json() == missing.json()
