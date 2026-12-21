from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

TaskText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TaskContent(BaseModel):
    statement: TaskText
    answer: TaskText


class TaskChanges(BaseModel):
    statement: TaskText | None = None
    answer: TaskText | None = None

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Передай условие или ответ непустой строкой.")
        return self


class TaskResponse(TaskContent):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    author_id: UUID
