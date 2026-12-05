"""Операции хранения, необходимые сценариям доступа."""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from olympiad_access.dto.accounts import AccountRecord, RoleRecord
from olympiad_access.dto.auth import Principal
from olympiad_contracts.permissions import Operation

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
        self, token_hash: bytes, now: datetime, *, include_operations: bool
    ) -> Principal | None: ...


class RolesStore(Protocol):
    async def lock_role_id(self, code: str) -> int: ...

    async def role_exists(self, role_id: int) -> bool: ...

    async def list_roles(self) -> Sequence[RoleRecord]: ...

    async def create(self, name: str) -> RoleRecord: ...

    async def get_code(self, role_id: int) -> str | None: ...

    async def lock_code(self, role_id: int) -> str | None: ...


class PermissionsStore(Protocol):
    async def list_catalog(self) -> list[tuple[str, str, str]]: ...

    async def existing_codes(self, codes: set[str]) -> set[str]: ...

    async def codes(self, role_id: int, role_code: str) -> tuple[str, ...]: ...

    async def update_grants(self, role_id: int, *, grant: set[str], revoke: set[str]) -> None: ...


class AccessState(Protocol):
    async def reserve_login_attempt(
        self, key: bytes, attempt_id: str, limit: int, window: int
    ) -> int: ...

    async def release_login_attempt(self, key: bytes, attempt_id: str) -> None: ...

    async def role_permissions(self, role_id: int, revision: int) -> tuple[str, ...] | None: ...

    async def store_role_permissions(
        self, role_id: int, revision: int, operations: tuple[str, ...]
    ) -> None: ...


class RegistrationStore(Protocol):
    async def register(self, service: str, operations: Sequence[Operation]) -> None: ...
