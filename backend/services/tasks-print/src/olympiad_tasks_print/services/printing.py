from asyncio import to_thread
from collections import Counter
from collections.abc import Callable
from json import dumps
from uuid import UUID, uuid4

from olympiad_tasks_print.domain.formats import MAX_SHEETS, BonusCode, PrintFormat
from olympiad_tasks_print.domain.operations import LIST_TASKS, PRINT_SHEETS, RESOLVE_SHEET
from olympiad_tasks_print.dto.printing import PrintSelection, PrintSetRecord, PrintSheetRecord
from olympiad_tasks_print.exceptions.tasks import (
    InvalidPrintSelection,
    PrintSetConflict,
    PrintSetNotFound,
    TaskDeleted,
    TaskNotFound,
)
from olympiad_tasks_print.services.access import AuthorizationService
from olympiad_tasks_print.services.renders import RenderQueue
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
        renders: RenderQueue,
    ) -> None:
        self.transaction = transaction
        self.authorization = authorization
        self.render_pdf = render_pdf
        self.cache = cache
        self.tasks = tasks
        self.renders = renders
        self.print_sets = print_sets

    async def create(
        self, token: str, selection: PrintSelection, issue_id: UUID | None = None
    ) -> tuple[UUID, bytes]:
        await self.authorization.require(token, PRINT_SHEETS)
        await self.authorization.require(token, LIST_TASKS)
        if not selection.task_ids:
            raise InvalidPrintSelection("Выбери хотя бы одну задачу.")
        if any(count < 0 for count in selection.bonus_counts.values()):
            raise InvalidPrintSelection("Количество бонусных бланков должно быть неотрицательным.")
        if selection.format == PrintFormat.DOMINO and any(selection.bonus_counts.values()):
            raise InvalidPrintSelection("Бонусные бланки доступны для обычного комплекта.")
        count = len(selection.task_ids) * len(selection.format.attempts)
        if count + sum(selection.bonus_counts.values()) > MAX_SHEETS:
            raise InvalidPrintSelection(f"В комплекте может быть не более {MAX_SHEETS} бланков.")
        if len(set(selection.task_ids)) != len(selection.task_ids):
            raise InvalidPrintSelection("Добавь каждую задачу в комплект один раз.")

        key = issue_id or uuid4()
        pdf = await self.renders.run(
            ("issue", key), lambda: self._create(selection, key), selection
        )
        return key, pdf

    async def _create(self, selection: PrintSelection, issue_id: UUID) -> bytes:
        async with self.transaction():
            existing = await self.print_sets.get(issue_id)
            if existing is None:
                await self._check_tasks(selection.task_ids, lock=False)
        if existing is not None:
            return await self._repeat(existing, selection)
        print_set, pdf = await to_thread(self._build_pdf, selection, issue_id)
        async with self.transaction():
            created = await self.print_sets.add_if_absent(print_set, pdf)
            if created:
                # При удалении во время рендера откатываем только новый выпуск.
                await self._check_tasks(selection.task_ids, lock=True)
        if not created:
            return await self._repeat(await self._stored_print_set(print_set.id), selection)
        if self.cache is not None:
            await self.cache.store(print_set.id, pdf)
        return pdf

    async def _repeat(self, existing: PrintSetRecord, selection: PrintSelection) -> bytes:
        task_ids = list(dict.fromkeys(s.task_id for s in existing.sheets if s.task_id is not None))
        bonuses = Counter(s.bonus for s in existing.sheets if s.bonus is not None)
        if (
            existing.team_number != selection.team_number
            or existing.format != selection.format
            or task_ids != selection.task_ids
            or bonuses != Counter(selection.bonus_counts)
        ):
            raise PrintSetConflict()
        return await self._pdf(existing.id, existing)

    async def _check_tasks(self, task_ids: list[UUID], *, lock: bool) -> None:
        selected = await self.tasks.deletion_states(task_ids, lock=lock)
        if len(selected) != len(task_ids):
            raise TaskNotFound()
        if any(deleted_at is not None for _, deleted_at in selected):
            raise TaskDeleted()

    def _build_pdf(self, selection: PrintSelection, set_id: UUID) -> tuple[PrintSetRecord, bytes]:
        print_set = self._issue_print_set(selection, set_id)
        return print_set, self.render_pdf(print_set)

    @classmethod
    def _issue_print_set(cls, selection: PrintSelection, set_id: UUID) -> PrintSetRecord:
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

    async def resolve(self, token: str, set_id: UUID, qr: str) -> PrintSetRecord:
        await self.authorization.require(token, RESOLVE_SHEET)
        record = await self._stored_print_set(set_id)
        if not any(sheet.qr_data == qr for sheet in record.sheets):
            raise PrintSetNotFound()
        return record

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
        return await self.renders.run(("download", set_id), lambda: self._pdf(set_id))

    async def _pdf(self, set_id: UUID, stored: PrintSetRecord | None = None) -> bytes:
        if self.cache is not None:
            cached = await self.cache.get(set_id)
            if cached is not None:
                return cached
        async with self.transaction():
            pdf = await self.print_sets.document(set_id)
        if pdf is None:
            print_set = stored or await self._stored_print_set(set_id)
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

    async def choices(self, token: str, team: int, offset: int) -> list[tuple[str, int | None]]:
        await self.authorization.require(token, RESOLVE_SHEET)
        async with self.transaction():
            return await self.print_sets.choices(team, offset)
