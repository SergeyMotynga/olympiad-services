"""Запись каталога для передачи между сценариями и хранилищем."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class TaskRecord:
    id: UUID
    statement: str
    answer: str
    author_id: UUID
    deleted_at: datetime | None = None
