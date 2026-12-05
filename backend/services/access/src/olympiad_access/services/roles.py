"""Управление ролями и назначениями операций."""

from collections.abc import Sequence

from olympiad_access.domain.permissions import ADMIN_ONLY, LIST_ROLES, MANAGE_ROLES
from olympiad_access.domain.roles import ADMIN_ROLE
from olympiad_access.dto.accounts import RoleRecord
from olympiad_access.exceptions.access import AccountNotFound, InvalidAccountData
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

    async def create_role(self, token: str, name: str) -> RoleRecord:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            return await self.roles.create(name)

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

    async def change_permissions(
        self,
        token: str,
        role_id: int,
        *,
        grant: tuple[str, ...] = (),
        revoke: tuple[str, ...] = (),
    ) -> tuple[str, ...]:
        async with self.transaction():
            await self.auth.require_operation(token, MANAGE_ROLES)
            role_code = await self.roles.lock_code(role_id)
            codes = set(grant) | set(revoke)
            if role_code is None or codes != await self.permissions.existing_codes(codes):
                raise AccountNotFound("Роль или операция не найдена.")
            if role_code == ADMIN_ROLE:
                raise InvalidAccountData(
                    "Встроенный администратор имеет все зарегистрированные права."
                )
            if ADMIN_ONLY.intersection(codes):
                raise InvalidAccountData("Эта операция доступна только администратору.")
            if set(grant).intersection(revoke):
                raise InvalidAccountData("Операцию можно либо выдать, либо отозвать.")
            await self.permissions.update_grants(role_id, grant=set(grant), revoke=set(revoke))
            return await self.permissions.codes(role_id, role_code)
