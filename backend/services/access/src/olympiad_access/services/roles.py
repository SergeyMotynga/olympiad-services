"""Получение справочника ролей."""

from collections.abc import Sequence

from olympiad_access.domain.permissions import LIST_ROLES
from olympiad_access.dto.accounts import RoleRecord
from olympiad_access.services.auth import AuthService
from olympiad_access.services.storage import RolesStore, Transaction


class RoleService:
    """Предоставляет администратору справочник ролей."""

    def __init__(self, transaction: Transaction, roles: RolesStore, auth: AuthService) -> None:
        self.transaction = transaction
        self.roles = roles
        self.auth = auth

    async def get_roles(self, token: str) -> Sequence[RoleRecord]:
        """Возвращает роли после проверки прав администратора."""
        async with self.transaction():
            await self.auth.require_operation(token, LIST_ROLES)
            return await self.roles.list_roles()
