"""Данные аккаунтов и ролей на выходе из хранилища."""

from dataclasses import dataclass
from uuid import UUID

from olympiad_access.domain.roles import RoleCode


@dataclass(frozen=True)
class AccountRecord:
    id: UUID
    login: str
    role_id: int


@dataclass(frozen=True)
class RoleRecord:
    id: int
    code: RoleCode
    name: str
