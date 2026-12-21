"""Нагрузка на HTTP-приём в отдельной тестовой БД. Запускать по одному профилю на процесс."""

import asyncio
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from io import BytesIO
from math import ceil
from time import perf_counter
from uuid import uuid4

import httpx
import zxingcpp
from alembic import command
from alembic.config import Config
from olympiad_submissions.main import app
from PIL import Image
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url


def prepare_database():
    url = os.environ["SUBMISSIONS_TEST_DATABASE_URL"]
    parsed = make_url(url)
    if parsed.database != "submissions_test" or parsed.username != "submissions_test_app":
        raise ValueError("Нужна отдельная база submissions_test и роль submissions_test_app.")
    os.environ["DATABASE_URL"] = url
    os.environ.pop("ACCESS_GRPC_TARGET", None)
    command.upgrade(Config("backend/services/submissions/alembic.ini"), "head")
    engine = create_engine(parsed.set(drivername="postgresql+psycopg"))
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE periods CASCADE"))
    engine.dispose()


def sample(task):
    qr = json.dumps(
        dict(
            version=1,
            set_id=str(uuid4()),
            sheet_id=str(uuid4()),
            team_number=12,
            format="standard",
            task_id=str(task),
        )
    )
    matrix = zxingcpp.create_barcode(qr, zxingcpp.BarcodeFormat.QRCode).to_image(scale=8)
    code = Image.frombytes("L", (matrix.shape[1], matrix.shape[0]), bytes(matrix))
    with Image.new("RGB", (2200, 1600), "white") as image, BytesIO() as data:
        image.paste(code, (100, 100))
        image.save(data, format="JPEG", quality=90)
        return qr, data.getvalue()


def peak_mib():
    if sys.platform == "win32":
        import psutil

        return psutil.Process().memory_info().peak_wset / 2**20
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


def p95(values):
    return round(sorted(values)[ceil(len(values) * 0.95) - 1] * 1000, 2) if values else None


async def measure(width):
    task, user = uuid4(), uuid4()
    photos = [sample(task) for _ in range(80)]
    queue, locks, durations = [], [], []

    async def check(token, operation):
        return user

    async def resolve(token, set_id, qr):
        return {1: task}

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"Authorization": "Bearer test"},
        ) as client,
    ):
        app.state.check, app.state.resolve = check, resolve
        deadline = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        assert (await client.post("/periods", json={"deadline": deadline})).status_code == 201
        submit = app.state.decoders.submit

        def timed_submit(fn, *args):
            start = perf_counter()

            def work():
                queue.append(perf_counter() - start)
                return fn(*args)

            return submit(work)

        app.state.decoders.submit = timed_submit
        engine = app.state.database.sync_engine

        @event.listens_for(engine, "before_cursor_execute")
        def before(conn, cursor, statement, params, context, many):
            if "FOR UPDATE" in statement:
                context.lock_start = perf_counter()

        @event.listens_for(engine, "after_cursor_execute")
        def after(conn, cursor, statement, params, context, many):
            if hasattr(context, "lock_start"):
                locks.append(perf_counter() - context.lock_start)

        async def send(qr, photo):
            start = perf_counter()
            response = await client.post(
                "/submissions",
                headers={"Idempotency-Key": str(uuid4())},
                data={"qr": qr},
                files={"photo": ("answer.jpg", photo, "image/jpeg")},
            )
            status = response.status_code
            durations.append((status, perf_counter() - start))
            if status == 503:
                assert response.headers.get("Retry-After") == "2"
            if status == 201:
                assert response.json()["status"] == "accepted"

        for offset in range(0, len(photos), width):
            await asyncio.gather(*(send(*p) for p in photos[offset : offset + width]))

    counts = Counter(status for status, _ in durations)
    print(
        json.dumps(
            dict(
                parallel=width,
                http=counts,
                bytes=len(photos[0][1]),
                p95_ms=p95([t for _, t in durations]),
                p95_success_ms=p95([t for s, t in durations if s == 201]),
                decoder_wait_p95_ms=p95(queue),
                lock_query_p95_ms=p95(locks),
                peak_mib=round(peak_mib(), 1),
            )
        )
    )
    assert counts == {201: 80} if width == 4 else counts == {201: 40, 503: 40}
    assert len(queue) == len(locks) == counts[201]


if __name__ == "__main__":
    width = int(sys.argv[1])
    if width not in (4, 8):
        raise SystemExit("Укажите 4 или 8.")
    prepare_database()
    asyncio.run(measure(width))
