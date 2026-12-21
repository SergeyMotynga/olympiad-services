from uuid import UUID

from fastapi import APIRouter, Query

from olympiad_tasks_print.api.deps import Catalog, Token
from olympiad_tasks_print.api.routes import ProtectedTaskRoute
from olympiad_tasks_print.domain.operations import CREATE_TASK, LIST_TASKS, UPDATE_TASK, registry
from olympiad_tasks_print.schemas.tasks import TaskChanges, TaskContent, TaskResponse

router = APIRouter(prefix="/tasks", tags=["Каталог задач"], route_class=ProtectedTaskRoute)


@router.post("", status_code=201, name=CREATE_TASK)
@registry.declare(CREATE_TASK, title="Создавать задачи")
async def create_task(data: TaskContent, token: Token, catalog: Catalog) -> TaskResponse:
    return TaskResponse.model_validate(await catalog.create(token, data.statement, data.answer))


@router.get("", name=LIST_TASKS)
@registry.declare(LIST_TASKS, title="Читать каталог задач")
async def list_tasks(
    token: Token,
    catalog: Catalog,
    limit: int = Query(50, ge=1, le=100),
    after: UUID | None = None,
    q: str = Query("", max_length=200),
) -> list[TaskResponse]:
    return [
        TaskResponse.model_validate(task)
        for task in await catalog.list_active(token, limit, after, q.strip())
    ]


@router.get("/{task_id}", name=LIST_TASKS)
async def get_task(task_id: UUID, token: Token, catalog: Catalog) -> TaskResponse:
    return TaskResponse.model_validate(await catalog.get(token, task_id))


@router.patch("/{task_id}", name=UPDATE_TASK)
@registry.declare(UPDATE_TASK, title="Редактировать и удалять задачи")
async def update_task(
    task_id: UUID, changes: TaskChanges, token: Token, catalog: Catalog
) -> TaskResponse:
    task = await catalog.update(token, task_id, statement=changes.statement, answer=changes.answer)
    return TaskResponse.model_validate(task)


@router.delete("/{task_id}", status_code=204, name=UPDATE_TASK)
async def delete_task(task_id: UUID, token: Token, catalog: Catalog) -> None:
    await catalog.delete(token, task_id)
