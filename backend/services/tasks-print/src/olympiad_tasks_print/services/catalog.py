from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from olympiad_tasks_print.domain.operations import CREATE_TASK, LIST_TASKS, UPDATE_TASK
from olympiad_tasks_print.dto.tasks import TaskRecord
from olympiad_tasks_print.exceptions.tasks import TaskDeleted, TaskNotFound
from olympiad_tasks_print.services.access import AuthorizationService
from olympiad_tasks_print.services.storage import CatalogStore, Transaction


class CatalogService:
    """Координирует работу с общим каталогом."""

    def __init__(
        self, transaction: Transaction, tasks: CatalogStore, authorization: AuthorizationService
    ) -> None:
        self.transaction = transaction
        self.authorization = authorization
        self.tasks = tasks

    async def create(self, token: str, statement: str, answer: str) -> TaskRecord:
        author_id = await self.authorization.require(token, CREATE_TASK)
        task = TaskRecord(id=uuid4(), statement=statement, answer=answer, author_id=author_id)
        async with self.transaction():
            self.tasks.add(task)
        return task

    async def list_active(
        self, token: str, limit: int, after: UUID | None, q: str
    ) -> Sequence[TaskRecord]:
        await self.authorization.require(token, LIST_TASKS)
        async with self.transaction():
            return await self.tasks.list_active(limit, after, q)

    async def get(self, token: str, task_id: UUID) -> TaskRecord:
        await self.authorization.require(token, LIST_TASKS)
        async with self.transaction():
            return await self._active_task(task_id)

    async def update(
        self, token: str, task_id: UUID, *, statement: str | None, answer: str | None
    ) -> TaskRecord:
        await self.authorization.require(token, UPDATE_TASK)
        async with self.transaction():
            task = await self._active_task(task_id, lock=True)
            task = replace(
                task,
                statement=task.statement if statement is None else statement,
                answer=task.answer if answer is None else answer,
            )
            await self.tasks.save(task)
        return task

    async def delete(self, token: str, task_id: UUID) -> None:
        await self.authorization.require(token, UPDATE_TASK)
        async with self.transaction():
            task = await self.tasks.get(task_id, lock=True)
            if task is None:
                raise TaskNotFound()
            if task.deleted_at is None:
                await self.tasks.save(replace(task, deleted_at=datetime.now(UTC)))

    async def _active_task(self, task_id: UUID, *, lock: bool = False) -> TaskRecord:
        task = await self.tasks.get(task_id, lock=lock)
        if task is None:
            raise TaskNotFound()
        if task.deleted_at is not None:
            raise TaskDeleted()
        return task
