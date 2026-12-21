from asyncio import CancelledError, create_task, sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from logging import getLogger

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from olympiad_access.repositories.permissions import PermissionRepository
from olympiad_access.repositories.sessions import SessionRepository

BATCH = 500
RETENTION = timedelta(days=1)


async def purge_sessions(engine: AsyncEngine) -> int:
    async with AsyncSession(engine) as db, db.begin():
        return await SessionRepository(db).purge(datetime.now(UTC) - RETENTION, BATCH)


async def periodic_cleanup(engine: AsyncEngine) -> None:
    delay = 60
    while True:
        await sleep(delay)
        try:
            count = await purge_sessions(engine)
            delay = 1 if count == BATCH else 3600
        except (SQLAlchemyError, OSError, TimeoutError):
            getLogger(__name__).exception("Ошибка очистки сессий")
            delay = 60


@asynccontextmanager
async def cleaning_sessions(engine: AsyncEngine) -> AsyncIterator[None]:
    worker = create_task(periodic_cleanup(engine))
    try:
        yield
    finally:
        worker.cancel()
        with suppress(CancelledError):
            await worker


async def retire_permission(engine: AsyncEngine, service: str, code: str) -> int:
    if service == "access" or not code.startswith(service + ":"):
        raise ValueError("Разрешены только операции внешнего сервиса с его префиксом.")
    async with AsyncSession(engine) as db, db.begin():
        return await PermissionRepository(db).retire(service, code)
