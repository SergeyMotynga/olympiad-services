from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from olympiad_tasks_print.models.printing import PrintSet


class PrintRepository:
    """Сохраняет комплект и загружает его бланки по порядку."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def add(self, print_set: PrintSet) -> None:
        self.db.add(print_set)

    async def get(self, set_id: UUID) -> PrintSet | None:
        return await self.db.get(PrintSet, set_id, options=(selectinload(PrintSet.sheets),))
