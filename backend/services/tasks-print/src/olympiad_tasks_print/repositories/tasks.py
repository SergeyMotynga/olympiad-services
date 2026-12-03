from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_tasks_print.models.tasks import Task


class TaskRepository:
    """Читает и сохраняет задачи каталога."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def add(self, task: Task) -> None:
        self.db.add(task)

    async def list_active(self) -> Sequence[Task]:
        query = select(Task).where(Task.deleted_at.is_(None)).order_by(Task.id)
        return (await self.db.scalars(query)).all()

    async def get(self, task_id: UUID, *, lock: bool = False) -> Task | None:
        return await self.db.get(Task, task_id, with_for_update=lock)

    async def deletion_states(
        self, task_ids: list[UUID], *, lock: bool
    ) -> Sequence[tuple[UUID, datetime | None]]:
        query = select(Task.id, Task.deleted_at).where(Task.id.in_(task_ids)).order_by(Task.id)
        if lock:
            query = query.with_for_update(read=True)
        return (await self.db.execute(query)).tuples().all()
