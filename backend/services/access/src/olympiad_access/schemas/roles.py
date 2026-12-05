"""HTTP-контракты ролей и каталога операций."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class NewRole(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$"
        ),
    ]


PermissionCode = Annotated[
    str, StringConstraints(min_length=1, max_length=100, pattern=r"^[^\x00]+$")
]


class PermissionChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grant: tuple[PermissionCode, ...] = Field(default=(), max_length=10_000)
    revoke: tuple[PermissionCode, ...] = Field(default=(), max_length=10_000)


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
