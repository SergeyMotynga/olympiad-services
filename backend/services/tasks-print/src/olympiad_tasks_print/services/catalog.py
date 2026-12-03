from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_tasks_print.exceptions.tasks import TaskDeleted, TaskNotFound
from olympiad_tasks_print.models.tasks import Task
from olympiad_tasks_print.repositories.tasks import TaskRepository
from olympiad_tasks_print.services.access import AuthorizationService


class CatalogService:
    """Координирует работу с общим каталогом."""

    def __init__(self, db: AsyncSession, authorization: AuthorizationService) -> None:
        self.db = db
        self.authorization = authorization
        self.tasks = TaskRepository(db)

    async def create(self, token: str, statement: str, answer: str) -> Task:
        author_id = await self.authorization.require(token, "tasks:create")
        task = Task(statement=statement, answer=answer, author_id=author_id)
        async with self.db.begin():
            self.tasks.add(task)
        return task

    async def list_active(self, token: str) -> Sequence[Task]:
        await self.authorization.require(token, "tasks:list")
        async with self.db.begin():
            return await self.tasks.list_active()

    async def get(self, token: str, task_id: UUID) -> Task:
        await self.authorization.require(token, "tasks:list")
        async with self.db.begin():
            return await self._active_task(task_id)

    async def update(
        self, token: str, task_id: UUID, *, statement: str | None, answer: str | None
    ) -> Task:
        await self.authorization.require(token, "tasks:update")
        async with self.db.begin():
            task = await self._active_task(task_id, lock=True)
            if statement is not None:
                task.statement = statement
            if answer is not None:
                task.answer = answer
        return task

    async def delete(self, token: str, task_id: UUID) -> None:
        await self.authorization.require(token, "tasks:update")
        async with self.db.begin():
            task = await self.tasks.get(task_id, lock=True)
            if task is None:
                raise TaskNotFound()
            if task.deleted_at is None:
                task.deleted_at = datetime.now(UTC)

    async def _active_task(self, task_id: UUID, *, lock: bool = False) -> Task:
        task = await self.tasks.get(task_id, lock=lock)
        if task is None:
            raise TaskNotFound()
        if task.deleted_at is not None:
            raise TaskDeleted()
        return task
