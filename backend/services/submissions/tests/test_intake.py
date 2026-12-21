from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from os import getenv
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from olympiad_submissions.main import app

pytestmark = pytest.mark.asyncio
ADMIN = {"Authorization": "Bearer admin"}
REP = {"Authorization": "Bearer representative"}
OTHER = {"Authorization": "Bearer other"}
NOW = datetime(2026, 12, 21, 8, tzinfo=UTC)
DEADLINE = NOW + timedelta(hours=1)
ACTORS = {name: uuid4() for name in ("admin", "representative", "other")}


async def access(token: str, operation: str) -> UUID | None:
    if token == "admin" or operation in {
        "submissions:create",
        "submissions:update",
        "submissions:list",
    }:
        return ACTORS.get(token)
    return None


@pytest_asyncio.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    url = getenv("SUBMISSIONS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Задай SUBMISSIONS_TEST_DATABASE_URL.")
    parsed = make_url(url)
    assert parsed.database == "submissions_test" and parsed.username == "submissions_test_app"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_engine(parsed.set(drivername="postgresql+psycopg"))
    try:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE periods CASCADE"))
    finally:
        engine.dispose()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        app.state.check = access
        app.state.resolve = resolve
        app.state.clock = lambda: NOW
        yield http


async def open_period(client: AsyncClient) -> None:
    result = await client.post("/periods", headers=ADMIN, json={"deadline": DEADLINE.isoformat()})
    assert result.status_code == 201


async def test_fixed_period(client: AsyncClient) -> None:
    body = {"deadline": DEADLINE.isoformat()}
    assert (await client.post("/periods", headers=REP, json=body)).status_code == 404
    assert (await client.get("/periods/current", headers=REP)).json() is None
    await open_period(client)
    assert (await client.post("/periods", headers=ADMIN, json=body)).status_code == 409
    current = (await client.get("/periods/current", headers=REP)).json()
    assert datetime.fromisoformat(current["deadline"]) == DEADLINE
    assert current["active"] is True
    app.state.clock = lambda: DEADLINE
    assert (await client.get("/periods/current", headers=REP)).json()["active"] is False
    assert (await client.post("/periods", headers=ADMIN, json=body)).status_code == 422


def photo(qr: str) -> bytes:
    from io import BytesIO

    import zxingcpp
    from PIL import Image

    matrix = zxingcpp.create_barcode(qr, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6)
    image = Image.frombytes("L", (matrix.shape[1], matrix.shape[0]), bytes(matrix))
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


TASK = uuid4()
SET = uuid4()


def code(**fields: object) -> str:
    import json

    payload = {
        "version": 1,
        "set_id": str(SET),
        "sheet_id": str(uuid4()),
        "team_number": 12,
        "format": "standard",
        **fields,
    }
    if "bonus" not in fields:
        payload["task_id"] = str(TASK)
    return json.dumps(payload, separators=(",", ":"))


async def resolve(token: str, set_id: UUID, qr: str) -> dict[int, UUID]:
    assert set_id == SET
    return {1: TASK}


async def send(
    client: AsyncClient, qr: str, *, number: int | None = None, key: UUID | None = None
) -> Response:
    data = {"qr": qr}
    if number is not None:
        data["task_number"] = str(number)
    return await client.post(
        "/submissions",
        headers={**REP, "Idempotency-Key": str(key or uuid4())},
        data=data,
        files={"photo": ("answer.png", photo(qr), "image/png")},
    )


async def test_receive_and_show_photo(client: AsyncClient) -> None:
    await open_period(client)
    qr = code()
    result = await send(client, qr)
    assert result.status_code == 201
    row = result.json()
    assert row["status"] == "accepted"
    assert row["task_number"] == 1 and row["team_number"] == 12
    assert row["author_id"] == str(ACTORS["representative"])
    assert (await client.get("/submissions", headers=OTHER)).json() == [row]
    url = f"/submissions/{row['id']}/photo"
    assert (await client.get(url, headers=OTHER)).content == photo(qr)
    assert (await client.get(url)).status_code == 401


async def test_retry_while_printing_is_down(client: AsyncClient) -> None:
    from olympiad_submissions.services.errors import Unavailable

    async def down(token: str, set_id: UUID, qr: str) -> dict[int, UUID]:
        raise Unavailable("Печать недоступна.")

    await open_period(client)
    qr, key = code(), uuid4()
    receipt = await send(client, qr, key=key)
    assert receipt.status_code == 201
    app.state.resolve = down
    retry = await send(client, qr, key=key)
    assert retry.status_code == 201 and retry.json() == receipt.json()
    assert (await send(client, qr, key=key, number=1)).status_code == 409
    for author, data in ((OTHER, photo(qr)), (REP, b"invalid")):
        result = await client.post(
            "/submissions",
            headers={**author, "Idempotency-Key": str(key)},
            data={"qr": qr},
            files={"photo": ("answer.png", data)},
        )
        assert result.status_code == 409
    assert (await send(client, code())).status_code == 503
    assert (await client.get("/submissions", headers=REP)).json() == [receipt.json()]


async def test_concurrent_retry_and_duplicate(client: AsyncClient) -> None:
    from asyncio import gather

    await open_period(client)
    qr = code()
    key = uuid4()
    first, retry = await gather(send(client, qr, key=key), send(client, qr, key=key))
    assert first.status_code == retry.status_code == 201
    assert first.json() == retry.json()
    assert (await send(client, code(), key=key)).status_code == 409
    assert (await send(client, qr)).status_code == 409
    another = code()
    pair = await gather(send(client, another), send(client, another))
    assert sorted(r.status_code for r in pair) == [201, 409]
    assert len((await client.get("/submissions", headers=REP)).json()) == 2


@pytest.mark.parametrize("changed", [False, True])
async def test_key_across_periods(client: AsyncClient, changed: bool) -> None:
    import asyncio

    await open_period(client)
    qr, key = code(), uuid4()
    first_upload = asyncio.Event()

    async def resolve_after_upload(token: str, set_id: UUID, qr: str) -> dict[int, UUID]:
        first_upload.set()
        return await resolve(token, set_id, qr)

    app.state.resolve = resolve_after_upload
    # Задерживаем обе вставки до завершения чтения в двух разных периодах.
    async with app.state.database.begin() as gate:
        await gate.execute(text("LOCK TABLE submissions IN SHARE MODE"))
        first = asyncio.create_task(send(client, qr, key=key))
        await asyncio.wait_for(first_upload.wait(), timeout=5)
        app.state.clock = lambda: DEADLINE
        deadline = (DEADLINE + timedelta(hours=1)).isoformat()
        opened = await client.post("/periods", headers=ADMIN, json={"deadline": deadline})
        assert opened.status_code == 201
        retry = asyncio.create_task(send(client, code() if changed else qr, key=key))
        waiting = text("""
            SELECT count(*) FROM pg_locks WHERE relation = 'submissions'::regclass
            AND mode = 'RowExclusiveLock' AND NOT granted
        """)
        async with asyncio.timeout(5):
            while await gate.scalar(waiting) < 2:
                await asyncio.sleep(0.01)
    results = await asyncio.gather(first, retry)
    assert sorted(r.status_code for r in results) == [201, 409 if changed else 201]
    saved = next(r.json() for r in results if r.status_code == 201)
    if not changed:
        assert results[0].json() == results[1].json()
    assert (await client.get("/submissions", headers=REP)).json() == [saved]


async def test_deadline_and_bonus_selection(client: AsyncClient) -> None:
    await open_period(client)
    bonus = code(bonus="multiply_3")
    invalid = await send(client, bonus, number=2)
    assert invalid.json()["reason"] == "Нет такой задачи в комплекте."
    valid = await send(client, bonus, number=1)
    assert valid.json()["task_id"] == str(TASK)
    assert valid.json()["bonus"] == "multiply_3"
    assert (await send(client, code())).json()["reason"] == "Задача закрыта бонусом."
    app.state.clock = lambda: DEADLINE
    late = await send(client, code(format="domino", attempt_number=2))
    assert late.json()["status"] == "rejected"
    assert late.json()["reason"] == "Время приёма истекло."
    assert late.json()["attempt_number"] == 2


async def test_edit_by_another_user_after_deadline(client: AsyncClient) -> None:
    await open_period(client)
    row = (await send(client, code(bonus="add_4"), number=2)).json()
    path = "/submissions/" + row["id"]
    app.state.clock = lambda: DEADLINE
    result = await client.patch(
        path, headers=OTHER, data={"revision": "1", "team_number": "15", "task_number": "1"}
    )
    assert result.status_code == 200
    updated = result.json()
    assert updated["received_at"] == row["received_at"]
    assert updated["author_id"] == row["author_id"]
    assert updated["edited_by"] == str(ACTORS["other"])
    assert updated["status"] == "accepted" and updated["team_number"] == 15
    assert (
        await client.patch(path, headers=REP, data={"revision": "1", "team_number": "16"})
    ).status_code == 409
    late = (await send(client, code(team_number=42))).json()
    replacement = code(team_number=43)
    result = await client.patch(
        "/submissions/" + late["id"],
        headers=OTHER,
        data={"revision": "1", "qr": replacement},
        files={"photo": ("new.png", photo(replacement))},
    )
    assert result.json()["status"] == "rejected"
    assert result.json()["team_number"] == 43
    assert (
        await client.get("/submissions/" + late["id"] + "/photo", headers=REP)
    ).content == photo(replacement)
    filters = {
        "team_number": 15,
        "task_number": 1,
        "author_id": row["author_id"],
        "status": "accepted",
    }
    assert (await client.get("/submissions", headers=REP, params=filters)).json() == [updated]
    for name, value in (
        ("team_number", "13"),
        ("task_number", "2"),
        ("author_id", str(ACTORS["other"])),
        ("status", "rejected"),
    ):
        assert (
            await client.get("/submissions", headers=REP, params={**filters, name: value})
        ).json() == []


@pytest.mark.parametrize("operation", ["submissions:create", "submissions:update"])
async def test_write_needs_list_even_on_retry(client: AsyncClient, operation: str) -> None:
    await open_period(client)
    qr, key = code(), uuid4()
    receipt = await send(client, qr, key=key)
    assert receipt.status_code == 201

    async def limited(token: str, permission: str) -> UUID | None:
        return ACTORS[token] if permission == operation else None

    app.state.check = limited
    if operation == "submissions:create":
        assert (await send(client, qr, key=key)).status_code == 404
        assert (await send(client, code())).status_code == 404
    else:
        result = await client.patch(
            f"/submissions/{key}", headers=REP, data={"revision": "1", "team_number": "18"}
        )
        assert result.status_code == 404
    app.state.check = access
    assert (await client.get("/submissions", headers=REP)).json() == [receipt.json()]


async def test_upload_limit_before_reading_body(client: AsyncClient) -> None:
    import asyncio

    await open_period(client)
    started, release = asyncio.Event(), asyncio.Event()
    waiting = 0

    async def hold(token: str, set_id: UUID, qr: str) -> dict[int, UUID]:
        nonlocal waiting
        waiting += 1
        if waiting == 4:
            started.set()
        await release.wait()
        return await resolve(token, set_id, qr)

    app.state.resolve = hold
    pending = asyncio.gather(*(send(client, code()) for _ in range(4)))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        for method, path in (("POST", "/submissions"), ("PATCH", f"/submissions/{uuid4()}")):
            result = await client.request(method, path, headers=REP, content=b"invalid")
            assert result.status_code == 503
            assert result.headers["Retry-After"] == "2"
        assert (await client.get("/submissions", headers=REP)).status_code == 200
    finally:
        release.set()
        results = await pending
    assert all(r.status_code == 201 for r in results)
    assert (await send(client, code())).status_code == 201


async def test_invalid_uploads_and_no_access(client: AsyncClient) -> None:
    await open_period(client)
    qr = code()
    for data, status in (
        (b"invalid", 422),
        (photo(code()), 422),
        (bytes(8 * 1024 * 1024 + 1), 413),
    ):
        result = await client.post(
            "/submissions",
            headers={**REP, "Idempotency-Key": str(uuid4())},
            data={"qr": qr},
            files={"photo": ("test.png", data)},
        )
        assert result.status_code == status
    assert (await client.get("/submissions", headers=REP)).json() == []
    assert (
        await client.post("/submissions", headers={"Authorization": "Bearer denied"})
    ).status_code == 404
    app.state.check = None
    assert (await client.post("/submissions", headers=REP)).status_code == 503


async def test_damaged_and_spare_copy(client: AsyncClient) -> None:
    from io import BytesIO

    from PIL import Image

    await open_period(client)
    qr = code()

    async def lookup() -> Response:
        return await client.post("/submissions/lookup", headers=REP, json={"qr": qr})

    assert (await lookup()).json() == {"accepted": False}
    raw = BytesIO()
    Image.new("RGB", (200, 100), "white").save(raw, format="JPEG")
    result = await client.post(
        "/submissions",
        headers={**REP, "Idempotency-Key": str(uuid4())},
        data={"manual": "true", "qr": qr, "task_number": "1"},
        files={"photo": ("damaged.jpg", raw.getvalue())},
    )
    assert result.status_code == 201
    assert result.json()["manual"]
    assert (await lookup()).json() == {"accepted": True}
    assert (await send(client, qr)).status_code == 409


async def test_attempts_count_only_accepted(client: AsyncClient) -> None:
    await open_period(client)
    await send(client, code(format="domino", attempt_number=1))
    await send(client, code(format="domino", attempt_number=2))
    app.state.clock = lambda: DEADLINE
    await send(client, code())
    result = await client.get("/submissions/stats", headers=REP)
    assert result.json() == [{"task_id": str(TASK), "attempts": 2}]


async def test_unconfigured_dependencies_not_ready(client: AsyncClient) -> None:
    assert (await client.get("/live")).status_code == 200
    assert (await client.get("/ready")).status_code == 503
