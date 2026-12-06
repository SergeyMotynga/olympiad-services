from asyncio import to_thread
from collections.abc import Callable
from json import dumps
from uuid import UUID, uuid4

from olympiad_tasks_print.domain.formats import BonusCode, PrintFormat
from olympiad_tasks_print.domain.operations import PRINT_SHEETS
from olympiad_tasks_print.dto.printing import PrintSelection, PrintSetRecord, PrintSheetRecord
from olympiad_tasks_print.exceptions.tasks import (
    InvalidPrintSelection,
    PrintSetNotFound,
    TaskDeleted,
    TaskNotFound,
)
from olympiad_tasks_print.services.access import AuthorizationService
from olympiad_tasks_print.services.storage import (
    PdfCache,
    PrintStore,
    TaskAvailability,
    Transaction,
)


class PrintService:
    """Выпускает бланки, сохраняет их QR и формирует PDF для печати."""

    def __init__(
        self,
        transaction: Transaction,
        tasks: TaskAvailability,
        print_sets: PrintStore,
        authorization: AuthorizationService,
        render_pdf: Callable[[PrintSetRecord], bytes],
        cache: PdfCache | None,
    ) -> None:
        self.transaction = transaction
        self.authorization = authorization
        self.render_pdf = render_pdf
        self.cache = cache
        self.tasks = tasks
        self.print_sets = print_sets

    async def create(self, token: str, selection: PrintSelection) -> tuple[UUID, bytes]:
        await self.authorization.require(token, PRINT_SHEETS)
        if not selection.task_ids:
            raise InvalidPrintSelection("Выбери хотя бы одну задачу.")
        if any(count < 0 for count in selection.bonus_counts.values()):
            raise InvalidPrintSelection("Количество бонусных бланков должно быть неотрицательным.")
        if selection.format == PrintFormat.DOMINO and any(selection.bonus_counts.values()):
            raise InvalidPrintSelection("Бонусные бланки доступны для обычного комплекта.")
        if len(set(selection.task_ids)) != len(selection.task_ids):
            raise InvalidPrintSelection("Добавь каждую задачу в комплект один раз.")

        async with self.transaction():
            await self._check_tasks(selection.task_ids, lock=False)
        print_set, pdf = await to_thread(self._build_pdf, selection)
        async with self.transaction():
            # Задачу могли удалить, пока формировался PDF.
            await self._check_tasks(selection.task_ids, lock=True)
            self.print_sets.add(print_set)
        if self.cache is not None:
            await self.cache.store(print_set.id, pdf)
        return print_set.id, pdf

    async def _check_tasks(self, task_ids: list[UUID], *, lock: bool) -> None:
        selected = await self.tasks.deletion_states(task_ids, lock=lock)
        if len(selected) != len(task_ids):
            raise TaskNotFound()
        if any(deleted_at is not None for _, deleted_at in selected):
            raise TaskDeleted()

    def _build_pdf(self, selection: PrintSelection) -> tuple[PrintSetRecord, bytes]:
        print_set = self._issue_print_set(selection)
        return print_set, self.render_pdf(print_set)

    @classmethod
    def _issue_print_set(cls, selection: PrintSelection) -> PrintSetRecord:
        set_id = uuid4()
        sheets = [
            cls._issue_sheet(
                set_id, selection, task_id=task_id, task_number=number, attempt=attempt
            )
            for number, task_id in enumerate(selection.task_ids, 1)
            for attempt in selection.format.attempts
        ]
        for bonus in BonusCode:
            sheets.extend(
                cls._issue_sheet(set_id, selection, bonus=bonus)
                for _ in range(selection.bonus_counts.get(bonus, 0))
            )
        return PrintSetRecord(set_id, selection.team_number, selection.format, tuple(sheets))

    async def get(self, token: str, set_id: UUID) -> PrintSetRecord:
        await self.authorization.require(token, PRINT_SHEETS)
        return await self._stored_print_set(set_id)

    async def _stored_print_set(self, set_id: UUID) -> PrintSetRecord:
        async with self.transaction():
            print_set = await self.print_sets.get(set_id)
            if print_set is None:
                raise PrintSetNotFound()
        return print_set

    async def reprint(self, token: str, set_id: UUID) -> bytes:
        await self.authorization.require(token, PRINT_SHEETS)
        if self.cache is not None:
            cached = await self.cache.get(set_id)
            if cached is not None:
                return cached
        print_set = await self._stored_print_set(set_id)
        pdf = await to_thread(self.render_pdf, print_set)
        if self.cache is not None:
            await self.cache.store(set_id, pdf)
        return pdf

    @staticmethod
    def _issue_sheet(
        set_id: UUID,
        selection: PrintSelection,
        *,
        task_id: UUID | None = None,
        task_number: int | None = None,
        attempt: int | None = None,
        bonus: BonusCode | None = None,
    ) -> PrintSheetRecord:
        sheet_id = uuid4()
        payload: dict[str, int | str] = {
            "version": 1,
            "set_id": str(set_id),
            "sheet_id": str(sheet_id),
            "team_number": selection.team_number,
            "format": selection.format.value,
        }
        if task_id is not None:
            payload["task_id"] = str(task_id)
        if attempt is not None:
            payload["attempt_number"] = attempt
        if bonus is not None:
            payload["bonus"] = bonus.value
        return PrintSheetRecord(
            id=sheet_id,
            task_id=task_id,
            task_number=task_number,
            attempt_number=attempt,
            bonus=bonus,
            qr_data=dumps(payload, separators=(",", ":")),
        )
