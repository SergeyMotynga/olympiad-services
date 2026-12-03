import json
from uuid import UUID

import pypdfium2 as pdfium  # type: ignore[import-untyped]
import pytest
import zxingcpp
from httpx import AsyncClient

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
