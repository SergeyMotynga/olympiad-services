import json
from asyncio import create_task, gather, get_running_loop, wait_for
from threading import Event
from uuid import UUID, uuid4

import pypdfium2 as pdfium  # type: ignore[import-untyped]
import pytest
import zxingcpp
from httpx import AsyncClient

from olympiad_tasks_print.dto.printing import PrintSetRecord
from olympiad_tasks_print.services.pdf import render_print_set

ADMIN = {"Authorization": "Bearer admin"}
AUTHOR = {"Authorization": "Bearer author"}


async def create_tasks(client: AsyncClient, count: int) -> list[str]:
    result = []
    for number in range(1, count + 1):
        response = await client.post(
            "/tasks", headers=AUTHOR, json={"statement": f"Условие {number}", "answer": "Эталон"}
        )
        assert response.status_code == 201
        result.append(response.json()["id"])
    return result


def decode_pdf(data: bytes) -> list[list[str]]:
    pages = []
    with pdfium.PdfDocument(data) as document:
        for page in document:
            try:
                bitmap = page.render(scale=3)
                try:
                    codes = zxingcpp.read_barcodes(
                        bitmap.to_pil(),
                        formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode),
                    )
                    pages.append([code.text for code in codes])
                finally:
                    bitmap.close()
            finally:
                page.close()
    return pages


@pytest.mark.asyncio
async def test_domino_has_two_attempts_and_keeps_qr_when_reprinted(client: AsyncClient) -> None:
    task_ids = await create_tasks(client, 3)
    request = {"team_number": 12, "format": "domino", "task_ids": task_ids}
    assert (await client.post("/print-sets", headers=AUTHOR, json=request)).status_code == 404

    issued = await client.post("/print-sets", headers=ADMIN, json=request)
    assert issued.status_code == 201
    assert issued.headers["content-type"] == "application/pdf"
    [page] = decode_pdf(issued.content)
    assert len(page) == 6
    payloads = [json.loads(code) for code in page]
    assert {(payload["task_id"], payload["attempt_number"]) for payload in payloads} == {
        (task_id, attempt) for task_id in task_ids for attempt in (1, 2)
    }
    assert len({UUID(payload["sheet_id"]) for payload in payloads}) == 6
    assert all(
        payload["team_number"] == 12
        and payload["format"] == "domino"
        and payload["version"] == 1
        and "task_number" not in payload
        and "answer" not in payload
        and "deadline" not in payload
        for payload in payloads
    )

    path = issued.headers["location"]
    stored = await client.get(path, headers=ADMIN)
    assert stored.status_code == 200
    assert stored.json()["tasks"] == [
        {"number": number, "task_id": task_id} for number, task_id in enumerate(task_ids, 1)
    ]
    assert {payload["set_id"] for payload in payloads} == {stored.json()["id"]}

    assert (await client.delete(f"/tasks/{task_ids[0]}", headers=AUTHOR)).status_code == 204
    reprinted = await client.get(f"{path}/pdf", headers=ADMIN)
    assert reprinted.status_code == 200
    assert decode_pdf(reprinted.content) == [page]
    assert (await client.post("/print-sets", headers=ADMIN, json=request)).status_code == 410


@pytest.mark.asyncio
async def test_cached_pdf_requires_live_access_and_recovers_after_a_miss(
    client: AsyncClient, pdf_documents: dict[UUID, bytes]
) -> None:
    [task_id] = await create_tasks(client, 1)
    issued = await client.post(
        "/print-sets",
        headers=ADMIN,
        json={"team_number": 2, "format": "standard", "task_ids": [task_id]},
    )
    assert issued.status_code == 201
    path = issued.headers["location"]
    set_id = UUID(path.split("/")[-1])
    assert pdf_documents[set_id] == issued.content

    pdf_documents[set_id] = b"%PDF-1.4 cached bytes"
    denied = await client.get(f"{path}/pdf", headers=AUTHOR)
    assert denied.status_code == 404
    unavailable = await client.get(f"{path}/pdf", headers={"Authorization": "Bearer unavailable"})
    assert unavailable.status_code == 503
    from_cache = await client.get(f"{path}/pdf", headers=ADMIN)
    assert from_cache.content == b"%PDF-1.4 cached bytes"

    pdf_documents.clear()
    recovered = await client.get(f"{path}/pdf", headers=ADMIN)
    assert decode_pdf(recovered.content) == decode_pdf(issued.content)
    assert pdf_documents[set_id] == recovered.content


@pytest.mark.asyncio
async def test_deletion_during_render_prevents_issuing_and_caching_a_set(
    client: AsyncClient, pdf_documents: dict[UUID, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    loop = get_running_loop()
    started = loop.create_future()
    resume = Event()

    def hold_render(print_set: PrintSetRecord) -> bytes:
        loop.call_soon_threadsafe(started.set_result, None)
        assert resume.wait(timeout=10)
        return render_print_set(print_set)

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", hold_render)
    [task_id] = await create_tasks(client, 1)
    pending = create_task(
        client.post(
            "/print-sets",
            headers=ADMIN,
            json={"team_number": 2, "format": "standard", "task_ids": [task_id]},
        )
    )
    try:
        await wait_for(started, 5)
        assert (await client.delete(f"/tasks/{task_id}", headers=AUTHOR)).status_code == 204
    finally:
        resume.set()
    rejected = await wait_for(pending, 10)
    assert rejected.status_code == 410
    assert pdf_documents == {}


@pytest.mark.asyncio
async def test_bonus_sheets_are_per_team_and_pdf_paginates(client: AsyncClient) -> None:
    task_ids = await create_tasks(client, 10)
    issued = await client.post(
        "/print-sets",
        headers=ADMIN,
        json={
            "team_number": 12,
            "format": "standard",
            "task_ids": task_ids,
            "bonus_counts": {"add_2": 2, "multiply_3": 1},
        },
    )
    assert issued.status_code == 201
    first, second = decode_pdf(issued.content)
    assert len(first) == 10
    assert len(second) == 3
    assert {json.loads(code)["task_id"] for code in first} == set(task_ids)
    bonus_payloads = [json.loads(code) for code in second]
    assert sorted(payload["bonus"] for payload in bonus_payloads) == [
        "add_2",
        "add_2",
        "multiply_3",
    ]
    assert all(
        "task_id" not in payload and "attempt_number" not in payload for payload in bonus_payloads
    )


@pytest.mark.asyncio
async def test_print_selection_rejects_bonus_for_domino_and_duplicates(client: AsyncClient) -> None:
    [task_id] = await create_tasks(client, 1)
    request = {"team_number": 12, "format": "domino", "task_ids": [task_id]}
    rejected = await client.post(
        "/print-sets", headers=ADMIN, json={**request, "bonus_counts": {"add_2": 1}}
    )
    assert rejected.status_code == 422
    duplicated = await client.post(
        "/print-sets", headers=ADMIN, json={**request, "task_ids": [task_id, task_id]}
    )
    assert duplicated.status_code == 422
    empty = await client.post("/print-sets", headers=ADMIN, json={**request, "task_ids": []})
    assert empty.status_code == 422
    negative = await client.post(
        "/print-sets",
        headers=ADMIN,
        json={**request, "format": "standard", "bonus_counts": {"add_2": -1}},
    )
    assert negative.status_code == 422


@pytest.mark.asyncio
async def test_sheet_limit_counts_attempts_and_all_bonuses_before_render(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, pdf_documents: dict[UUID, bytes]
) -> None:
    rendered: list[int] = []

    def render(record: PrintSetRecord) -> bytes:
        rendered.append(len(record.sheets))
        return b"%PDF"

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", render)
    ids = await create_tasks(client, 51)
    standard = {"team_number": 1, "format": "standard", "task_ids": ids[:1]}
    domino = {"team_number": 1, "format": "domino"}
    for selection in (
        {**standard, "bonus_counts": {"add_2": 50, "multiply_3": 50}},
        {**domino, "task_ids": ids},
    ):
        key = str(uuid4())
        result = await client.post(
            "/print-sets", headers={**ADMIN, "Idempotency-Key": key}, json=selection
        )
        assert result.status_code == 422
        assert (await client.get(f"/print-sets/{key}", headers=ADMIN)).status_code == 404
    assert not rendered and not pdf_documents
    for selection in (
        {**standard, "bonus_counts": {"add_2": 49, "multiply_3": 50}},
        {**domino, "task_ids": ids[:50]},
    ):
        assert (await client.post("/print-sets", headers=ADMIN, json=selection)).status_code == 201
    assert rendered == [100, 100]


@pytest.mark.asyncio
async def test_retry_after_lost_response_reuses_committed_qr(
    client: AsyncClient, pdf_documents: dict[UUID, bytes]
) -> None:
    ids = await create_tasks(client, 2)
    body = {"team_number": 2, "format": "standard", "task_ids": ids, "bonus_counts": {"add_2": 1}}
    key = "a187d20d-4202-4c10-aeeb-65b9266ac249"
    headers = {**ADMIN, "Idempotency-Key": key}
    lost = await client.post("/print-sets", headers=headers, json=body)
    assert lost.status_code == 201
    pdf_documents.clear()
    retry = await client.post("/print-sets", headers=headers, json=body)
    assert retry.headers["location"] == lost.headers["location"]
    assert decode_pdf(retry.content) == decode_pdf(lost.content)
    changed = await client.post(
        "/print-sets", headers=headers, json={**body, "task_ids": ids[::-1]}
    )
    assert changed.status_code == 409
    new = await client.post(
        "/print-sets",
        headers={**ADMIN, "Idempotency-Key": "f04ec618-6ad2-4d55-8365-ee6ab1af291e"},
        json=body,
    )
    assert new.headers["location"] != lost.headers["location"]
    assert decode_pdf(new.content) != decode_pdf(lost.content)


@pytest.mark.asyncio
async def test_concurrent_issue_requests_return_same_sheets(client: AsyncClient) -> None:
    body = {"team_number": 12, "format": "domino", "task_ids": await create_tasks(client, 1)}
    headers = {**ADMIN, "Idempotency-Key": "f99e47f3-20a0-4c22-9f2d-c45da18834fc"}
    first, second = await gather(
        client.post("/print-sets", headers=headers, json=body),
        client.post("/print-sets", headers=headers, json=body),
    )
    assert first.status_code == second.status_code == 201
    assert first.headers["location"] == second.headers["location"]
    assert decode_pdf(first.content) == decode_pdf(second.content)
    stored = await client.get(first.headers["location"] + "/pdf", headers=ADMIN)
    assert decode_pdf(stored.content) == decode_pdf(first.content)


@pytest.mark.asyncio
async def test_slow_retry_keeps_issued_set_after_task_deletion(
    second_instance: AsyncClient, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    loop = get_running_loop()
    started = loop.create_future()
    resume = Event()

    def hold_first_render(record: PrintSetRecord) -> bytes:
        if not started.done():
            loop.call_soon_threadsafe(started.set_result, None)
            assert resume.wait(timeout=10)
        return render_print_set(record)

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", hold_first_render)
    [task_id] = await create_tasks(client, 1)
    body = {"team_number": 1, "format": "standard", "task_ids": [task_id]}
    headers = {**ADMIN, "Idempotency-Key": str(uuid4())}
    pending = create_task(client.post("/print-sets", headers=headers, json=body))
    try:
        await wait_for(started, 5)
        issued = await second_instance.post("/print-sets", headers=headers, json=body)
        assert issued.status_code == 201
        assert (await client.delete(f"/tasks/{task_id}", headers=AUTHOR)).status_code == 204
    finally:
        resume.set()
    retry = await wait_for(pending, 10)
    assert retry.status_code == 201
    assert retry.content == issued.content


@pytest.mark.asyncio
async def test_resolve_issued_qr_without_print_permission(client: AsyncClient) -> None:
    [task] = await create_tasks(client, 1)
    issued = await client.post(
        "/print-sets",
        headers=ADMIN,
        json={
            "team_number": 12,
            "format": "standard",
            "task_ids": [task],
            "bonus_counts": {"add_2": 1},
        },
    )
    path = issued.headers["location"]
    [codes] = decode_pdf(issued.content)
    representative = {"Authorization": "Bearer representative"}
    assert (await client.get(path, headers=representative)).status_code == 404
    for code in codes:
        url = path + "/resolve"
        result = await client.post(url, headers=representative, json={"qr": code})
        assert result.status_code == 200
        assert result.json() == {"tasks": [{"number": 1, "task_id": task}]}
        assert (await client.post(url, headers=AUTHOR, json={"qr": code})).status_code == 404
        changed = code.replace('"team_number":12', '"team_number":13')
        assert (
            await client.post(url, headers=representative, json={"qr": changed})
        ).status_code == 404


@pytest.mark.asyncio
async def test_manual_choices_only_include_requested_team(client: AsyncClient) -> None:
    tasks = await create_tasks(client, 1)
    for team in (12, 13):
        issued = await client.post(
            "/print-sets",
            headers=ADMIN,
            json={"team_number": team, "task_ids": tasks, "format": "domino"},
        )
    url = "/print-sets/teams/13/sheets"
    assert (await client.get(url, headers=AUTHOR)).status_code == 404
    response = await client.get(url, headers={"Authorization": "Bearer representative"})
    assert response.status_code == 200
    [page] = decode_pdf(issued.content)
    assert sorted(x["qr"] for x in response.json()) == sorted(page)
    assert [x["task_number"] for x in response.json()] == [1, 1]


@pytest.mark.asyncio
async def test_saved_document_survives_cache_eviction(
    client: AsyncClient, pdf_documents: dict[UUID, bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    tasks = await create_tasks(client, 1)
    issued = await client.post(
        "/print-sets",
        headers=ADMIN,
        json={"team_number": 5, "task_ids": tasks, "format": "standard"},
    )
    pdf_documents.clear()

    def unexpected_render(record: PrintSetRecord) -> bytes:
        pytest.fail("Повторный рендер выданного комплекта")

    monkeypatch.setattr("olympiad_tasks_print.wiring.render_print_set", unexpected_render)
    downloaded = await client.get(issued.headers["location"] + "/pdf", headers=ADMIN)
    assert downloaded.content == issued.content
