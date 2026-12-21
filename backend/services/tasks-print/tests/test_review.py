from asyncio import gather
from socket import socket
from uuid import UUID, uuid4

import grpc
import pytest
from httpx import AsyncClient

from olympiad_tasks_print.dto.printing import PrintSetRecord
from olympiad_tasks_print.main import create_tasks_app
from olympiad_tasks_print.services.pdf import render_print_set

pytestmark = pytest.mark.asyncio
ADMIN = {"Authorization": "Bearer admin"}
AUTHOR = {"Authorization": "Bearer author"}
PRINTER = {"Authorization": "Bearer printer"}


@pytest.mark.parametrize("target", [None, "  "])
async def test_missing_target(
    database_url: str, monkeypatch: pytest.MonkeyPatch, target: str | None
) -> None:
    monkeypatch.delenv("ACCESS_GRPC_TARGET", raising=False)
    if target:
        monkeypatch.setenv("ACCESS_GRPC_TARGET", target)
    app = create_tasks_app()
    with pytest.raises(RuntimeError, match="ACCESS_GRPC_TARGET"):
        async with app.router.lifespan_context(app):
            pass


async def test_unavailable_access(database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with socket() as unused:
        unused.bind(("127.0.0.1", 0))
        monkeypatch.setenv("ACCESS_GRPC_TARGET", f"127.0.0.1:{unused.getsockname()[1]}")
        monkeypatch.setenv("TASKS_REGISTRATION_TOKEN", "example")
        app = create_tasks_app()
        with pytest.raises(grpc.aio.AioRpcError) as failure:
            async with app.router.lifespan_context(app):
                pass
        assert failure.value.code() == grpc.StatusCode.DEADLINE_EXCEEDED


async def test_catalog_page_and_literal_search(client: AsyncClient) -> None:
    for name in ("Лёд", "Вода", "Пар"):
        await client.post(
            "/tasks",
            headers=AUTHOR,
            json={"statement": name, "answer": "100%" if name == "Вода" else "0"},
        )
    page = (await client.get("/tasks?limit=2", headers=AUTHOR)).json()
    assert len(page) == 2
    tail = (await client.get("/tasks?limit=2&after=" + page[-1]["id"], headers=AUTHOR)).json()
    assert len(tail) == 1 and tail[0] not in page
    assert (await client.get("/tasks?limit=101", headers=ADMIN)).status_code == 422
    for query in ("вода", "%"):
        result = await client.get("/tasks", params={"q": query}, headers=AUTHOR)
        assert [row["statement"] for row in result.json()] == ["Вода"]


async def test_print_rights_and_shared_render(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    pdf_documents: dict[UUID, bytes],
    database_url: str,
) -> None:
    calls = []

    def render(record: PrintSetRecord) -> bytes:
        calls.append(record.id)
        return render_print_set(record)

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", render)
    task = await client.post("/tasks", headers=AUTHOR, json={"statement": "1+1", "answer": "2"})
    body = {"team_number": 1, "format": "standard", "task_ids": [task.json()["id"]]}
    key = str(uuid4())
    headers = {**ADMIN, "Idempotency-Key": key}
    for role in (AUTHOR, PRINTER):
        assert (await client.post("/print-sets", headers=role, json=body)).status_code == 404
        assert (await client.post("/print-sets", headers=role, json={})).status_code == 404
    results = await gather(
        *(client.post("/print-sets", headers=headers, json=body) for _ in range(4))
    )
    assert all(r.status_code == 201 and r.content == results[0].content for r in results)
    assert len(calls) == 1
    url = results[0].headers["location"] + "/pdf"
    assert (await client.get(url, headers=AUTHOR)).status_code == 404
    pdf_documents.clear()
    downloads = await gather(*(client.get(url, headers=PRINTER) for _ in range(6)))
    assert all(r.status_code == 200 and r.content == downloads[0].content for r in downloads)
    assert len(calls) == 1

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    engine = create_engine(make_url(database_url).set(drivername="postgresql+psycopg"))
    with engine.begin() as conn:
        conn.execute(text("UPDATE print_sets SET document=NULL WHERE id=:key"), {"key": UUID(key)})
    engine.dispose()
    pdf_documents.clear()
    downloads = await gather(*(client.get(url, headers=PRINTER) for _ in range(6)))
    assert all(r.status_code == 200 and r.content == downloads[0].content for r in downloads)
    assert len(calls) == 2


async def test_queue_limits(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from asyncio import FIRST_COMPLETED, create_task, wait
    from threading import Event

    gate = Event()
    calls: list[UUID] = []

    def render(record: PrintSetRecord) -> bytes:
        calls.append(record.id)
        assert gate.wait(10)
        return b"pdf"

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", render)
    task = await client.post("/tasks", headers=AUTHOR, json={"statement": "1+1", "answer": "2"})
    body = {"team_number": 1, "format": "standard", "task_ids": [task.json()["id"]]}
    pending = [create_task(client.post("/print-sets", headers=ADMIN, json=body)) for _ in range(9)]
    try:
        done, _ = await wait(pending, timeout=5, return_when=FIRST_COMPLETED)
        assert len(done) == 1
        busy = done.pop().result()
        assert busy.status_code == 503 and busy.headers["Retry-After"] == "2"
        assert len(calls) <= 2
    finally:
        gate.set()
        responses = await gather(*pending)
    assert sum(r.status_code == 201 for r in responses) == 8
    assert (await client.post("/print-sets", headers=ADMIN, json=body)).status_code == 201
