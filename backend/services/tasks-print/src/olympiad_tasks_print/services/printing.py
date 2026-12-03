from asyncio import to_thread
from json import dumps
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_tasks_print.domain.formats import BonusCode, PrintFormat
from olympiad_tasks_print.dto.printing import PrintSelection
from olympiad_tasks_print.exceptions.tasks import (
    InvalidPrintSelection,
    PrintSetNotFound,
    TaskDeleted,
    TaskNotFound,
)
from olympiad_tasks_print.models.printing import PrintSet, PrintSheet
from olympiad_tasks_print.repositories.printing import PrintRepository
from olympiad_tasks_print.repositories.tasks import TaskRepository
from olympiad_tasks_print.services.access import AuthorizationService
from olympiad_tasks_print.services.pdf import render_print_set


class PrintService:
    """Выпускает бланки, сохраняет их QR и формирует PDF для печати."""

    def __init__(self, db: AsyncSession, authorization: AuthorizationService) -> None:
        self.db = db
        self.authorization = authorization
        self.tasks = TaskRepository(db)
        self.print_sets = PrintRepository(db)

    async def create(self, token: str, selection: PrintSelection) -> tuple[UUID, bytes]:
        await self.authorization.require(token, "tasks:print")
        if not selection.task_ids:
            raise InvalidPrintSelection("Выбери хотя бы одну задачу.")
        if any(count < 0 for count in selection.bonus_counts.values()):
            raise InvalidPrintSelection("Количество бонусных бланков должно быть неотрицательным.")
        if selection.format == PrintFormat.DOMINO and any(selection.bonus_counts.values()):
            raise InvalidPrintSelection("Бонусные бланки доступны для обычного комплекта.")
        if len(set(selection.task_ids)) != len(selection.task_ids):
            raise InvalidPrintSelection("Добавь каждую задачу в комплект один раз.")

        async with self.db.begin():
            await self._check_tasks(selection.task_ids, lock=False)
        print_set, pdf = await to_thread(self._build_pdf, selection)
        async with self.db.begin():
            # Задачу могли удалить, пока формировался PDF.
            await self._check_tasks(selection.task_ids, lock=True)
            self.print_sets.add(print_set)
        return print_set.id, pdf

    async def _check_tasks(self, task_ids: list[UUID], *, lock: bool) -> None:
        selected = await self.tasks.deletion_states(task_ids, lock=lock)
        if len(selected) != len(task_ids):
            raise TaskNotFound()
        if any(deleted_at is not None for _, deleted_at in selected):
            raise TaskDeleted()

    @classmethod
    def _build_pdf(cls, selection: PrintSelection) -> tuple[PrintSet, bytes]:
        print_set = PrintSet(
            id=uuid4(), team_number=selection.team_number, format=selection.format.value, sheets=[]
        )
        for number, task_id in enumerate(selection.task_ids, 1):
            for attempt in selection.format.attempts:
                cls._add_sheet(print_set, task_id=task_id, task_number=number, attempt=attempt)
        for bonus in BonusCode:
            for _ in range(selection.bonus_counts.get(bonus, 0)):
                cls._add_sheet(print_set, bonus=bonus)
        return print_set, render_print_set(print_set)

    async def get(self, token: str, set_id: UUID) -> PrintSet:
        await self.authorization.require(token, "tasks:print")
        async with self.db.begin():
            print_set = await self.print_sets.get(set_id)
            if print_set is None:
                raise PrintSetNotFound()
        return print_set

    async def reprint(self, token: str, set_id: UUID) -> bytes:
        print_set = await self.get(token, set_id)
        return await to_thread(render_print_set, print_set)

    @staticmethod
    def _add_sheet(
        print_set: PrintSet,
        *,
        task_id: UUID | None = None,
        task_number: int | None = None,
        attempt: int | None = None,
        bonus: BonusCode | None = None,
    ) -> None:
        sheet_id = uuid4()
        payload: dict[str, int | str] = {
            "version": 1,
            "set_id": str(print_set.id),
            "sheet_id": str(sheet_id),
            "team_number": print_set.team_number,
            "format": print_set.format,
        }
        if task_id is not None:
            payload["task_id"] = str(task_id)
        if attempt is not None:
            payload["attempt_number"] = attempt
        if bonus is not None:
            payload["bonus"] = bonus.value
        print_set.sheets.append(
            PrintSheet(
                id=sheet_id,
                position=len(print_set.sheets) + 1,
                task_id=task_id,
                task_number=task_number,
                attempt_number=attempt,
                bonus=bonus,
                qr_data=dumps(payload, separators=(",", ":")),
            )
        )
