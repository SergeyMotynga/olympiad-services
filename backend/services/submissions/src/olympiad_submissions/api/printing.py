from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from olympiad_submissions.services.errors import Invalid, Unavailable


class NumberedTask(BaseModel):
    number: int
    task_id: UUID


class Tasks(BaseModel):
    tasks: list[NumberedTask]


class Printing:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def __call__(self, token: str, set_id: UUID, qr: str) -> dict[int, UUID]:
        try:
            response = await self.client.post(
                f"/print-sets/{set_id}/resolve",
                headers={"Authorization": f"Bearer {token}"},
                json={"qr": qr},
            )
            if response.status_code == 404:
                raise Invalid("Бланк не найден или нет права просмотра.")
            response.raise_for_status()
            tasks = Tasks.model_validate_json(response.content).tasks
            return {task.number: task.task_id for task in tasks}
        except (httpx.HTTPError, ValidationError) as exc:
            raise Unavailable("Не удалось связаться с сервисом печати.") from exc
