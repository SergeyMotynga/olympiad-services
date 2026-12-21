import os
import sys
from asyncio import gather
from math import ceil
from time import perf_counter
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from olympiad_tasks_print.dto.printing import PrintSetRecord
from olympiad_tasks_print.services.pdf import render_print_set

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.getenv("MEASURE_PRINT") != "1", reason="MEASURE_PRINT=1"),
]
HEADERS = {"Authorization": "Bearer admin"}


def p95(samples: list[float]) -> float:
    return round(sorted(samples)[ceil(len(samples) * 0.95) - 1] * 1000, 2)


@pytest.mark.parametrize("size", [500, 5000])
async def test_catalog_load(client: AsyncClient, database_url: str, size: int) -> None:
    engine = create_engine(make_url(database_url).set(drivername="postgresql+psycopg"))
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO tasks(id,statement,answer,author_id)
          SELECT gen_random_uuid(),repeat('Условие задачи. ',20)||n,n::text,gen_random_uuid()
          FROM generate_series(1,:size) n"""),
            {"size": size},
        )
        conn.execute(text("ANALYZE tasks"))
    await client.get("/tasks", headers=HEADERS)
    samples = []
    for _ in range(25):
        start = perf_counter()
        response = await client.get("/tasks", headers=HEADERS)
        samples.append(perf_counter() - start)
        assert response.status_code == 200
    rows = len(response.json())
    with engine.connect() as conn:
        plan = conn.execute(
            text("""EXPLAIN (ANALYZE,FORMAT JSON)
            SELECT * FROM tasks WHERE deleted_at IS NULL ORDER BY id LIMIT :rows"""),
            {"rows": rows},
        ).scalar_one()[0]["Plan"]
        while plan.get("Plans"):
            plan = plan["Plans"][0]
    engine.dispose()
    print(
        "catalog",
        size,
        "bytes",
        len(response.content),
        "returned",
        rows,
        "scanned",
        plan["Actual Rows"] + plan.get("Rows Removed by Filter", 0),
        "p95 ms",
        p95(samples),
    )


async def test_pdf_load(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, pdf_documents: dict[UUID, bytes]
) -> None:
    import resource

    task = await client.post("/tasks", headers=HEADERS, json={"statement": "2+2", "answer": "4"})
    issued = await client.post(
        "/print-sets",
        headers=HEADERS,
        json={
            "team_number": 1,
            "format": "standard",
            "task_ids": [task.json()["id"]],
            "bonus_counts": {"add_2": 99},
        },
    )
    assert issued.status_code == 201
    url = issued.headers["location"] + "/pdf"
    calls: list[UUID] = []

    def render(record: PrintSetRecord) -> bytes:
        calls.append(record.id)
        return render_print_set(record)

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", render)
    pdf_documents.clear()

    async def download() -> float:
        start = perf_counter()
        response = await client.get(url, headers=HEADERS)
        assert response.status_code == 200
        return perf_counter() - start

    samples = await gather(*(download() for _ in range(8)))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        "8 downloads, renders",
        len(calls),
        "p95 ms",
        p95(samples),
        "peak MiB",
        round(rss / (1048576 if sys.platform == "darwin" else 1024), 1),
    )
