from asyncio import get_running_loop
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from olympiad_submissions.repositories.intake import Filters, IntakeRepository, Period, Submission
from olympiad_submissions.services.errors import Conflict, Invalid
from olympiad_submissions.services.sheets import Sheet, verify_photo
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

Resolver = Callable[[str, UUID, str], Awaitable[dict[int, UUID]]]


class Intake:
    def __init__(
        self,
        db: AsyncSession,
        at: datetime,
        author: UUID,
        token: str,
        resolve: Resolver,
        decoders: ThreadPoolExecutor,
    ) -> None:
        self.db = db
        self.store = IntakeRepository(db)
        self.at = at
        self.author = author
        self.token = token
        self.resolve = resolve
        self.decoders = decoders

    async def decode(self, photo: bytes, qr: str, manual: bool) -> tuple[Sheet, str]:
        return await get_running_loop().run_in_executor(
            self.decoders, verify_photo, photo, qr, manual
        )

    async def open(self, deadline: datetime) -> Period:
        if deadline <= self.at:
            raise Invalid("Укажите будущий срок окончания.")
        period = Period(opened_at=self.at, deadline=deadline, author_id=self.author)
        try:
            async with self.db.begin():
                self.db.add(period)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23P01":
                raise
            raise Conflict("Приём уже открыт.") from exc
        return period

    async def current(self) -> Period | None:
        return await self.store.current(self.at)

    def receipt(self, entry: Submission, fingerprint: bytes) -> Submission:
        if entry.author_id != self.author or entry.fingerprint != fingerprint:
            raise Conflict("Ключ отправки уже использован.")
        return entry

    async def submit(
        self, key: UUID, photo: bytes, qr: str, task_number: int | None, manual: bool = False
    ) -> Submission:
        digest = sha256(photo)
        digest.update(f":{task_number}:{manual}:{qr}".encode())
        fingerprint = digest.digest()
        async with self.db.begin():
            if previous := await self.db.get(Submission, key):
                return self.receipt(previous, fingerprint)
        sheet, media_type = await self.decode(photo, qr, manual)
        tasks = await self.resolve(self.token, sheet.set_id, qr)
        number = select_task(sheet, tasks, task_number)
        async with self.db.begin():
            period = await self.current()
            if period is None:
                raise Conflict("Приём ещё не открыт.")
            await self.store.lock_period(period.id)
            entry = Submission(
                id=key,
                period_id=period.id,
                author_id=self.author,
                received_at=self.at,
                fingerprint=fingerprint,
                team_number=sheet.team_number,
                sheet_id=sheet.sheet_id,
                qr=qr,
                manual=manual,
                photo=photo,
                media_type=media_type,
                task_number=number,
                task_id=tasks.get(number) if number else None,
                attempt_number=sheet.attempt_number,
                bonus=sheet.bonus,
            )
            await self.decide(entry, period)
            return self.receipt(await self.store.insert_or_get(entry), fingerprint)

    async def stats(self) -> list[tuple[UUID, int]]:
        period = await self.current()
        return await self.store.stats(period.id) if period else []

    async def history(self, filters: Filters) -> Sequence[Submission]:
        return await self.store.history(filters)

    async def photo(self, id: UUID) -> tuple[bytes, str] | None:
        return await self.store.photo(id)

    async def decide(self, entry: Submission, period: Period) -> None:
        if await self.store.accepted(entry.period_id, entry.sheet_id, entry.id):
            raise Conflict("Бланк уже принят. Исправьте его в истории.")
        if entry.received_at >= period.deadline:
            entry.reason = "Время приёма истекло."
        elif entry.task_id is None:
            entry.reason = "Нет такой задачи в комплекте."
        elif await self.store.closed_by_bonus(entry):
            entry.reason = "Задача закрыта бонусом."
        else:
            entry.reason = None

    async def lookup(self, qr: str) -> bool:
        from pydantic import ValidationError

        try:
            sheet = Sheet.model_validate_json(qr)
        except ValidationError as exc:
            raise Invalid("Некорректный QR.") from exc
        await self.resolve(self.token, sheet.set_id, qr)
        period = await self.current()
        return period is not None and await self.store.accepted(period.id, sheet.sheet_id)

    async def correct(
        self,
        id: UUID,
        revision: int,
        team_number: int | None,
        task_number: int | None,
        photo: bytes | None,
        qr: str | None,
        manual: bool = False,
    ) -> Submission | None:
        if (photo is None) != (qr is None):
            raise Invalid("Для замены нужны фото и QR.")
        if photo is None and team_number is None and task_number is None:
            raise Invalid("Укажите исправление.")
        async with self.db.begin():
            original = await self.db.get(Submission, id)
            if not original:
                return None
            period_id = original.period_id
            previous_qr = original.qr
        if photo is not None and qr is not None:
            sheet, media_type = await self.decode(photo, qr, manual)
        else:
            sheet = Sheet.model_validate_json(previous_qr)
        tasks = await self.resolve(self.token, sheet.set_id, qr or previous_qr)
        async with self.db.begin():
            period = await self.store.lock_period(period_id)
            entry = await self.db.get_one(Submission, id, populate_existing=True)
            if entry.revision != revision:
                raise Conflict("Запись изменилась. Обновите историю.")
            if photo is not None and qr is not None:
                entry.photo = photo
                entry.media_type = media_type
                entry.qr = qr
                entry.manual = manual
                entry.sheet_id = sheet.sheet_id
                entry.bonus = sheet.bonus
                entry.attempt_number = sheet.attempt_number
                entry.team_number = sheet.team_number
            elif sheet.bonus and task_number is None:
                task_number = entry.task_number
            if team_number is not None:
                entry.team_number = team_number
            number = select_task(sheet, tasks, task_number)
            entry.task_number = number
            entry.task_id = tasks.get(number) if number else None
            entry.edited_by = self.author
            entry.edited_at = self.at
            entry.revision += 1
            with self.db.no_autoflush:
                await self.decide(entry, period)
        return entry


def select_task(sheet: Sheet, tasks: dict[int, UUID], task_number: int | None) -> int | None:
    if sheet.bonus:
        return task_number
    number = next((n for n, id in tasks.items() if id == sheet.task_id), None)
    if task_number is not None and task_number != number:
        raise Invalid("Номер задачи не совпадает с QR.")
    return number
