from dataclasses import dataclass, field
from uuid import UUID

from olympiad_tasks_print.domain.formats import BonusCode, PrintFormat


@dataclass(frozen=True)
class PrintSelection:
    """Выбор администратора перед выпуском комплекта."""

    team_number: int
    format: PrintFormat
    task_ids: list[UUID]
    bonus_counts: dict[BonusCode, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PrintSheetRecord:
    id: UUID
    task_id: UUID | None
    task_number: int | None
    attempt_number: int | None
    bonus: BonusCode | None
    qr_data: str


@dataclass(frozen=True)
class PrintSetRecord:
    id: UUID
    team_number: int
    format: PrintFormat
    sheets: tuple[PrintSheetRecord, ...]
