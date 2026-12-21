"""Контракты хранилищ для сценариев задач и печати."""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from olympiad_tasks_print.dto.printing import PrintSetRecord
from olympiad_tasks_print.dto.tasks import TaskRecord

Transaction = Callable[[], AbstractAsyncContextManager[object]]


class CatalogStore(Protocol):
    def add(self, task: TaskRecord) -> None: ...

    async def get(self, task_id: UUID, *, lock: bool = False) -> TaskRecord | None: ...

    async def list_active(self, limit: int, after: UUID | None, q: str) -> Sequence[TaskRecord]: ...

    async def save(self, task: TaskRecord) -> None: ...


class TaskAvailability(Protocol):
    async def deletion_states(
        self, task_ids: list[UUID], *, lock: bool
    ) -> Sequence[tuple[UUID, datetime | None]]: ...


class PrintStore(Protocol):
    async def choices(self, team: int, offset: int) -> list[tuple[str, int | None]]: ...
    async def document(self, id: UUID) -> bytes | None: ...

    async def add_if_absent(self, print_set: PrintSetRecord, pdf: bytes) -> bool: ...

    async def get(self, set_id: UUID) -> PrintSetRecord | None: ...


class PdfCache(Protocol):
    async def get(self, set_id: UUID) -> bytes | None: ...

    async def store(self, set_id: UUID, pdf: bytes) -> None: ...
