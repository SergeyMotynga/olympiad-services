from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from olympiad_tasks_print.domain.formats import MAX_SHEETS, BonusCode, PrintFormat

TeamNumber = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
BonusCount = Annotated[int, Field(strict=True, ge=0, le=MAX_SHEETS)]


class PrintSetRequest(BaseModel):
    team_number: TeamNumber
    format: PrintFormat
    task_ids: list[UUID] = Field(max_length=MAX_SHEETS)
    bonus_counts: dict[BonusCode, BonusCount] = Field(default_factory=dict)


class NumberedTask(BaseModel):
    number: int
    task_id: UUID


class PrintSetResponse(BaseModel):
    id: UUID
    team_number: int
    format: PrintFormat
    tasks: list[NumberedTask]


class ResolveRequest(BaseModel):
    qr: str = Field(min_length=1, max_length=1024)


class SheetTasks(BaseModel):
    tasks: list[NumberedTask]


class ManualChoice(BaseModel):
    qr: str
    task_number: int | None
