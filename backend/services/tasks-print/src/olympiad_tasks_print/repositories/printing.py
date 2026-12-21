from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from olympiad_tasks_print.domain.formats import BonusCode, PrintFormat
from olympiad_tasks_print.dto.printing import PrintSetRecord, PrintSheetRecord
from olympiad_tasks_print.models.printing import PrintSet, PrintSheet


class PrintRepository:
    """Сохраняет комплект и загружает его бланки по порядку."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def document(self, id: UUID) -> bytes | None:
        from sqlalchemy import select

        return (await self.db.scalars(select(PrintSet.document).where(PrintSet.id == id))).first()

    async def add_if_absent(self, print_set: PrintSetRecord, pdf: bytes) -> bool:
        query = (
            insert(PrintSet)
            .values(
                document=pdf,
                id=print_set.id,
                team_number=print_set.team_number,
                format=print_set.format.value,
            )
            .on_conflict_do_nothing(index_elements=[PrintSet.id])
            .returning(PrintSet.id)
        )
        if await self.db.scalar(query) is None:
            return False
        sheets = [
            PrintSheet(
                id=sheet.id,
                set_id=print_set.id,
                position=position,
                task_id=sheet.task_id,
                task_number=sheet.task_number,
                attempt_number=sheet.attempt_number,
                bonus=sheet.bonus.value if sheet.bonus is not None else None,
                qr_data=sheet.qr_data,
            )
            for position, sheet in enumerate(print_set.sheets, 1)
        ]
        self.db.add_all(sheets)
        return True

    async def get(self, set_id: UUID) -> PrintSetRecord | None:
        stored = await self.db.get(PrintSet, set_id, options=(selectinload(PrintSet.sheets),))
        if stored is None:
            return None
        sheets = tuple(
            PrintSheetRecord(
                sheet.id,
                sheet.task_id,
                sheet.task_number,
                sheet.attempt_number,
                BonusCode(sheet.bonus) if sheet.bonus is not None else None,
                sheet.qr_data,
            )
            for sheet in stored.sheets
        )
        return PrintSetRecord(stored.id, stored.team_number, PrintFormat(stored.format), sheets)

    async def choices(self, team: int, offset: int) -> list[tuple[str, int | None]]:
        from sqlalchemy import select

        query = (
            select(PrintSheet.qr_data, PrintSheet.task_number)
            .join(PrintSet)
            .where(PrintSet.team_number == team)
            .order_by(PrintSet.id, PrintSheet.position)
            .offset(offset)
            .limit(100)
        )
        return [(qr, number) for qr, number in await self.db.execute(query)]
