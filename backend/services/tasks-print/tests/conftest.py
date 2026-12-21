from collections.abc import AsyncIterator, Iterator
from os import getenv
from pathlib import Path
from uuid import UUID

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from olympiad_tasks_print.exceptions.tasks import AccessUnavailable
from olympiad_tasks_print.main import create_tasks_app

TEST_AUTHOR = UUID("b70b6612-c57d-4710-a0cf-3534e8caddbc")
SECOND_AUTHOR = UUID("f0da954e-8318-43b7-ae28-4d3086b6ad98")
TEST_ADMIN = UUID("d2006d96-ff02-4201-af46-d31980e632f5")


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    """Мигрирует отдельную базу каталога и печати."""
    value = getenv("TASKS_PRINT_TEST_DATABASE_URL")
    if not value:
        pytest.skip("Для тестов PostgreSQL задай TASKS_PRINT_TEST_DATABASE_URL.")
    url = make_url(value)
    if url.database != "tasks_print_test" or url.username != "tasks_print_test_app":
        pytest.fail("Тестам нужна отдельная база tasks_print_test с ролью tasks_print_test_app.")
    with pytest.MonkeyPatch.context() as environment:
        environment.setenv("DATABASE_URL", value)
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(config, "head")
        yield value


async def check_access(token: str, operation: str) -> UUID | None:
    """Имитирует внешний сервис доступа с актуальной матрицей ролей."""
    if token == "unavailable":
        raise AccessUnavailable()
    if token == "representative" and operation == "submissions:list":
        return SECOND_AUTHOR
    if token == "printer" and operation == "tasks:print":
        return TEST_AUTHOR
    if token == "admin":
        return TEST_ADMIN
    if operation in {"tasks:list", "tasks:create", "tasks:update"}:
        return {"author": TEST_AUTHOR, "second-author": SECOND_AUTHOR}.get(token)
    return None


class MemoryPdfCache:
    def __init__(self, documents: dict[UUID, bytes]) -> None:
        self.documents = documents

    async def get(self, set_id: UUID) -> bytes | None:
        return self.documents.get(set_id)

    async def store(self, set_id: UUID, pdf: bytes) -> None:
        self.documents[set_id] = pdf


@pytest.fixture
def pdf_documents() -> dict[UUID, bytes]:
    return {}


@pytest.fixture
def clean_tasks(database_url: str) -> None:
    """Очищает отдельную БД перед HTTP-сценарием."""
    engine = create_engine(make_url(database_url).set(drivername="postgresql+psycopg"))
    try:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE print_sets, tasks CASCADE"))
    finally:
        engine.dispose()


@pytest_asyncio.fixture
async def client(clean_tasks: None, pdf_documents: dict[UUID, bytes]) -> AsyncIterator[AsyncClient]:
    app = create_tasks_app(check_access, pdf_cache=MemoryPdfCache(pdf_documents))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http


@pytest_asyncio.fixture
async def redis_client(
    clean_tasks: None, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[tuple[AsyncClient, Redis]]:
    url = getenv("TASKS_PRINT_TEST_REDIS_URL")
    if url is None:
        pytest.skip("Для проверки кеша задай TASKS_PRINT_TEST_REDIS_URL.")
    monkeypatch.setenv("TASKS_PRINT_REDIS_URL", url)
    app = create_tasks_app(check_access)
    async with (
        Redis.from_url(url) as cache,
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http, cache


@pytest_asyncio.fixture
async def second_instance(database_url: str) -> AsyncIterator[AsyncClient]:
    app = create_tasks_app(check_access, pdf_cache=MemoryPdfCache({}))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http
