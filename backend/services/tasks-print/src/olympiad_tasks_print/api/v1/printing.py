from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Path, Query, Response

from olympiad_tasks_print.api.deps import Printing, Token
from olympiad_tasks_print.api.routes import ProtectedTaskRoute
from olympiad_tasks_print.domain.operations import PRINT_SHEETS, RESOLVE_SHEET, registry
from olympiad_tasks_print.dto.printing import PrintSelection, PrintSetRecord
from olympiad_tasks_print.schemas.printing import (
    ManualChoice,
    NumberedTask,
    PrintSetRequest,
    PrintSetResponse,
    ResolveRequest,
    SheetTasks,
)

router = APIRouter(prefix="/print-sets", tags=["Печать бланков"], route_class=ProtectedTaskRoute)


class PDFResponse(Response):
    media_type = "application/pdf"


@router.post("", status_code=201, response_class=PDFResponse, name=PRINT_SHEETS)
@registry.declare(PRINT_SHEETS, title="Печатать бланки")
async def create_print_set(
    data: PrintSetRequest,
    token: Token,
    printing: Printing,
    idempotency_key: Annotated[UUID | None, Header()] = None,
) -> PDFResponse:
    selection = PrintSelection(data.team_number, data.format, data.task_ids, data.bonus_counts)
    set_id, pdf = await printing.create(token, selection, idempotency_key)
    return PDFResponse(
        pdf,
        status_code=201,
        headers={
            "Location": f"/print-sets/{set_id}",
            "Content-Disposition": f'attachment; filename="sheets-{set_id}.pdf"',
        },
    )


@router.get("/{set_id}", name=PRINT_SHEETS)
async def get_print_set(set_id: UUID, token: Token, printing: Printing) -> PrintSetResponse:
    print_set = await printing.get(token, set_id)
    return PrintSetResponse(
        id=set_id,
        team_number=print_set.team_number,
        format=print_set.format,
        tasks=numbered_tasks(print_set),
    )


@router.post("/{set_id}/resolve", name=RESOLVE_SHEET)
async def resolve_sheet(
    set_id: UUID, data: ResolveRequest, token: Token, printing: Printing
) -> SheetTasks:
    return SheetTasks(tasks=numbered_tasks(await printing.resolve(token, set_id, data.qr)))


def numbered_tasks(print_set: PrintSetRecord) -> list[NumberedTask]:
    task_ids = {
        sheet.task_number: sheet.task_id
        for sheet in print_set.sheets
        if sheet.task_number is not None and sheet.task_id is not None
    }
    return [NumberedTask(number=number, task_id=task_id) for number, task_id in task_ids.items()]


@router.get("/{set_id}/pdf", response_class=PDFResponse, name=PRINT_SHEETS)
async def reprint_set(set_id: UUID, token: Token, printing: Printing) -> PDFResponse:
    pdf = await printing.reprint(token, set_id)
    return PDFResponse(
        pdf, headers={"Content-Disposition": f'attachment; filename="sheets-{set_id}.pdf"'}
    )


@router.get("/teams/{team}/sheets", name=RESOLVE_SHEET)
async def choices(
    team: Annotated[int, Path(gt=0, le=2**63 - 1)],
    token: Token,
    printing: Printing,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
) -> list[ManualChoice]:
    return [
        ManualChoice(qr=qr, task_number=number)
        for qr, number in await printing.choices(token, team, offset)
    ]
