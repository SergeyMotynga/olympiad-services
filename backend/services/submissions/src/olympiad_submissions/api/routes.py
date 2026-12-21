from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.routing import APIRoute
from fastapi.security import HTTPBearer
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_submissions.api.access import registry
from olympiad_submissions.repositories.intake import Filters, IntakeRepository
from olympiad_submissions.services.errors import Unavailable
from olympiad_submissions.services.intake import Intake

bearer = HTTPBearer(auto_error=False)
WRITE_OPERATIONS = {"submissions:create", "submissions:update"}


MAX_PHOTO = 8 * 1024 * 1024


class LimitedRequest(Request):
    async def stream(self) -> AsyncGenerator[bytes, None]:
        total = 0
        async for part in super().stream():
            total += len(part)
            if total > MAX_PHOTO + 16384:
                raise HTTPException(413, "Запрос слишком большой.")
            yield part


async def read_photo(photo: UploadFile) -> bytes:
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "Размер фото не должен превышать 8 МБ.")
    return data


class ProtectedRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def protected(request: Request) -> Response:
            credentials = await bearer(request)
            if credentials is None:
                raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
            request = LimitedRequest(request.scope, request.receive)
            await request.body()
            request.state.at = request.app.state.clock()
            check = request.app.state.check
            if check is None:
                raise Unavailable("Сервис доступа недоступен.")
            author = await check(credentials.credentials, self.name)
            if author is None:
                raise HTTPException(404)
            if self.name in WRITE_OPERATIONS:
                reader = await check(credentials.credentials, "submissions:list")
                if reader != author:
                    raise HTTPException(404)
            request.state.author = author
            request.state.token = credentials.credentials
            return await handle(request)

        async def limited(request: Request) -> Response:
            slots = request.app.state.uploads
            if slots.locked():
                raise HTTPException(
                    503, "Много загрузок. Повторите отправку.", headers={"Retry-After": "2"}
                )
            async with slots:
                return await protected(request)

        return limited if self.name in WRITE_OPERATIONS else protected


router = APIRouter(route_class=ProtectedRoute, dependencies=[Depends(bearer)])


async def intake(request: Request) -> AsyncIterator[Intake]:
    async with AsyncSession(
        request.app.state.database, expire_on_commit=False, autoflush=False
    ) as db:
        yield Intake(
            IntakeRepository(db),
            db.begin,
            request.state.at,
            request.state.author,
            request.state.token,
            request.app.state.resolve,
            request.app.state.decoders,
        )


Service = Annotated[Intake, Depends(intake)]


class Deadline(BaseModel):
    deadline: AwareDatetime


class Window(Deadline):
    id: UUID
    active: bool


@router.post("/periods", status_code=201, name="submissions:open")
@registry.declare("submissions:open", title="Открывать приём бланков")
async def open_period(data: Deadline, service: Service) -> Window:
    period = await service.open(data.deadline)
    return Window(id=period.id, deadline=period.deadline, active=True)


@router.get("/periods/current", name="submissions:list")
@registry.declare("submissions:list", title="Смотреть бланки и период приёма")
async def current(service: Service) -> Window | None:
    period = await service.current()
    if not period:
        return None
    return Window(id=period.id, deadline=period.deadline, active=service.at < period.deadline)


class Entry(BaseModel):
    id: UUID
    period_id: UUID
    author_id: UUID
    received_at: AwareDatetime
    team_number: int
    task_number: int | None
    task_id: UUID | None
    manual: bool
    bonus: str | None
    attempt_number: int | None
    status: str
    reason: str | None
    revision: int
    edited_by: UUID | None
    edited_at: AwareDatetime | None


@router.post("/submissions", name="submissions:create", status_code=201)
@registry.declare("submissions:create", title="Отправлять бланки")
async def submit(
    service: Service,
    photo: UploadFile,
    qr: Annotated[str, Form(max_length=1024)],
    idempotency_key: Annotated[UUID, Header()],
    manual: Annotated[bool, Form()] = False,
    task_number: Annotated[int | None, Form(gt=0, le=100)] = None,
) -> Entry:
    row = await service.submit(idempotency_key, await read_photo(photo), qr, task_number, manual)
    return Entry.model_validate(row, from_attributes=True)


@router.get("/submissions", name="submissions:list")
async def history(
    service: Service,
    team_number: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None,
    task_number: Annotated[int | None, Query(gt=0, le=100)] = None,
    author_id: UUID | None = None,
    status: Literal["accepted", "rejected"] | None = None,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
) -> list[Entry]:
    return [
        Entry.model_validate(row, from_attributes=True)
        for row in await service.history(
            Filters(team_number, task_number, author_id, status, offset)
        )
    ]


@router.get("/submissions/{id}/photo", name="submissions:list")
async def photo(id: UUID, service: Service) -> Response:
    result = await service.photo(id)
    if not result:
        raise HTTPException(404)
    return Response(result[0], media_type=result[1], headers={"X-Content-Type-Options": "nosniff"})


@router.patch("/submissions/{id}", name="submissions:update")
@registry.declare("submissions:update", title="Исправлять бланки")
async def correct(
    service: Service,
    id: UUID,
    revision: Annotated[int, Form(gt=0)],
    photo: UploadFile | None = None,
    qr: Annotated[str | None, Form(max_length=1024)] = None,
    manual: Annotated[bool, Form()] = False,
    task_number: Annotated[int | None, Form(gt=0, le=100)] = None,
    team_number: Annotated[int | None, Form(gt=0, le=2**63 - 1)] = None,
) -> Entry:
    row = await service.correct(
        id,
        revision,
        team_number,
        task_number,
        await read_photo(photo) if photo else None,
        qr,
        manual,
    )
    if not row:
        raise HTTPException(404)
    return Entry.model_validate(row, from_attributes=True)


class Lookup(BaseModel):
    qr: str = Field(max_length=1024)


@router.post("/submissions/lookup", name="submissions:list")
async def lookup(body: Lookup, service: Service) -> dict[str, bool]:
    return {"accepted": await service.lookup(body.qr)}


class Attempts(BaseModel):
    task_id: UUID
    attempts: int


@router.get("/submissions/stats", name="submissions:list")
async def stats(service: Service) -> list[Attempts]:
    return [Attempts(task_id=task, attempts=count) for task, count in await service.stats()]
