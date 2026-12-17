"""Данные аккаунтов и ролей на выходе из хранилища."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class AccountRecord:
    id: UUID
    login: str
    role_id: int


@dataclass(frozen=True)
class RoleRecord:
    id: int
    code: str
    name: str
