"""Управление ролями и назначениями операций."""

from collections.abc import Sequence

from olympiad_access.domain.permissions import ADMIN_ONLY, LIST_ROLES, MANAGE_ROLES
from olympiad_access.domain.roles import ADMIN_ROLE
from olympiad_access.dto.accounts import RoleRecord
from olympiad_access.exceptions.access import AccountNotFound, Conflict, InvalidAccountData
from olympiad_access.services.auth import AuthService
from olympiad_access.services.storage import PermissionsStore, RolesStore, Transaction


class RoleService:
    def __init__(
        self,
        transaction: Transaction,
        roles: RolesStore,
        auth: AuthService,
        permissions: PermissionsStore,
    ) -> None:
        self.transaction = transaction
        self.roles = roles
        self.auth = auth
        self.permissions = permissions

    async def get_roles(self, token: str) -> Sequence[RoleRecord]:
        async with self.transaction():
            await self.auth.require_operation(token, LIST_ROLES)
            return await self.roles.list_roles()

    async def create_role(self, token: str, code: str, name: str) -> RoleRecord:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            created = await self.roles.create(code, name)
            if created is None:
                raise Conflict("Код роли уже занят.")
            return created

    async def get_catalog(self, token: str) -> list[tuple[str, str, str]]:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            return await self.permissions.list_catalog()

    async def get_role_permissions(self, token: str, role_id: int) -> tuple[str, ...]:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            role_code = await self.roles.get_code(role_id)
            if role_code is None:
                raise AccountNotFound("Роль не найдена.")
            return await self.permissions.codes(role_id, role_code)

    async def assign(self, token: str, role_id: int, code: str, *, granted: bool) -> None:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            role_code = await self.roles.lock_code(role_id)
            if role_code is None or not await self.permissions.exists(code):
                raise AccountNotFound("Роль или операция не найдена.")
            if role_code == ADMIN_ROLE:
                raise InvalidAccountData(
                    "Встроенный администратор имеет все зарегистрированные права."
                )
            if code in ADMIN_ONLY:
                raise InvalidAccountData("Эта операция доступна только администратору.")
            await self.permissions.set_grant(role_id, code, granted)
