"""HTTP-контракты ролей и каталога операций."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class NewRole(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{1,31}$")]
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
        ),
    ]


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str


class PermissionResponse(BaseModel):
    code: str
    service_code: str
    title: str
    assignable: bool
