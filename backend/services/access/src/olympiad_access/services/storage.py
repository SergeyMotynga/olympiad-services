"""Операции хранения, необходимые сценариям доступа."""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from olympiad_access.domain.roles import RoleCode
from olympiad_access.dto.accounts import AccountRecord, RoleRecord

Transaction = Callable[[], AbstractAsyncContextManager[object]]


class CredentialsReader(Protocol):
    async def find_credentials(self, login: str) -> tuple[UUID, str] | None: ...


class AccountsStore(Protocol):
    async def role_is_assigned(self, value: int) -> bool: ...

    async def insert_account(
        self, login: str, password_hash: str, assigned_role: int
    ) -> AccountRecord | None: ...

    async def update_role(self, account_id: UUID, value: int) -> AccountRecord | None: ...


class SessionsStore(Protocol):
    async def insert_session(
        self, account_id: UUID, token_hash: bytes, created_at: datetime, expires_at: datetime
    ) -> None: ...

    async def revoke_session(self, token_hash: bytes, now: datetime) -> bool: ...

    async def find_session_account(
        self, token_hash: bytes, now: datetime
    ) -> tuple[UUID, str, str, datetime] | None: ...


class RolesStore(Protocol):
    async def lock_role_id(self, code: RoleCode) -> int: ...

    async def role_exists(self, role_id: int) -> bool: ...

    async def list_roles(self) -> Sequence[RoleRecord]: ...


class LoginAttemptsStore(Protocol):
    async def claim(self, key: bytes, now: datetime, expires_at: datetime, limit: int) -> bool: ...
