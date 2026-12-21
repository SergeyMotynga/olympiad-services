from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_tasks_print.dto.tasks import TaskRecord
from olympiad_tasks_print.models.tasks import Task


def _task_record(task: Task) -> TaskRecord:
    return TaskRecord(task.id, task.statement, task.answer, task.author_id, task.deleted_at)


class TaskRepository:
    """Читает и сохраняет задачи каталога."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def add(self, task: TaskRecord) -> None:
        self.db.add(
            Task(id=task.id, statement=task.statement, answer=task.answer, author_id=task.author_id)
        )

    async def save(self, task: TaskRecord) -> None:
        await self.db.execute(
            update(Task)
            .where(Task.id == task.id)
            .values(statement=task.statement, answer=task.answer, deleted_at=task.deleted_at)
        )

    async def list_active(self, limit: int, after: UUID | None, q: str) -> Sequence[TaskRecord]:
        query = select(Task).where(Task.deleted_at.is_(None)).order_by(Task.id).limit(limit)
        if after is not None:
            query = query.where(Task.id > after)
        if q:
            query = query.where(
                Task.statement.icontains(q, autoescape=True)
                | Task.answer.icontains(q, autoescape=True)
            )
        return [_task_record(task) for task in await self.db.scalars(query)]

    async def get(self, task_id: UUID, *, lock: bool = False) -> TaskRecord | None:
        task = await self.db.get(Task, task_id, with_for_update=lock)
        return _task_record(task) if task is not None else None

    async def deletion_states(
        self, task_ids: list[UUID], *, lock: bool
    ) -> Sequence[tuple[UUID, datetime | None]]:
        query = select(Task.id, Task.deleted_at).where(Task.id.in_(task_ids)).order_by(Task.id)
        if lock:
            query = query.with_for_update(read=True)
        return (await self.db.execute(query)).tuples().all()
