"""Управление аккаунтами."""

from uuid import UUID

from olympiad_access.core.security import hash_password
from olympiad_access.domain.permissions import CHANGE_ACCOUNT_ROLE, CREATE_ACCOUNT
from olympiad_access.domain.roles import ADMIN_ROLE
from olympiad_access.dto.accounts import AccountRecord
from olympiad_access.exceptions.access import (
    AccountNotFound,
    AdminAlreadyExists,
    Conflict,
    DuplicateLogin,
    InvalidAccountData,
)
from olympiad_access.services.auth import AuthService
from olympiad_access.services.storage import AccountsStore, RolesStore, Transaction
from olympiad_access.validators.credentials import normalize_login, validate_password


class AccountService:
    """Создаёт аккаунты и назначает роли."""

    def __init__(
        self,
        transaction: Transaction,
        accounts: AccountsStore,
        roles: RolesStore,
        auth: AuthService,
    ) -> None:
        self.transaction = transaction
        self.accounts = accounts
        self.roles = roles
        self.auth = auth

    async def bootstrap_admin(self, login: str, password: str) -> None:
        """Создаёт первого администратора и защищает от одновременного запуска скрипта."""
        login = normalize_login(login)
        password_hash = await hash_password(validate_password(password))
        async with self.transaction():
            admin_role = await self.roles.lock_role_id(ADMIN_ROLE)
            if await self.accounts.role_is_assigned(admin_role):
                raise AdminAlreadyExists("Аккаунт администратора уже существует.")
            if await self.accounts.insert_account(login, password_hash, admin_role) is None:
                raise DuplicateLogin("Логин уже занят.")

    async def create_account(
        self, token: str, login: str, password: str, role_id: int
    ) -> AccountRecord:
        """Создаёт аккаунт с назначенной администратором ролью."""
        async with self.transaction():
            await self.auth.require_operation(token, CREATE_ACCOUNT)
            normalized_login = normalize_login(login)
            await self._ensure_role(role_id)
        password_hash = await hash_password(validate_password(password))
        async with self.transaction():
            await self.auth.require_operation(token, CREATE_ACCOUNT)
            await self._ensure_role(role_id)
            account = await self.accounts.insert_account(normalized_login, password_hash, role_id)
            if account is None:
                raise DuplicateLogin("Логин уже занят.")
        return account

    async def change_role(self, token: str, account_id: UUID, role_id: int) -> AccountRecord:
        """Меняет роль аккаунта. Существующие сессии используют новое значение."""
        async with self.transaction():
            admin_role = await self.roles.lock_role_id(ADMIN_ROLE)
            await self.auth.require_operation(token, CHANGE_ACCOUNT_ROLE)
            await self._ensure_role(role_id)
            account = await self.accounts.update_role(account_id, role_id)
            if account is None:
                raise AccountNotFound("Аккаунт не найден.")
            if not await self.accounts.role_is_assigned(admin_role):
                raise Conflict("В системе должен остаться хотя бы один администратор.")
        return account

    async def _ensure_role(self, role_id: int) -> None:
        """Проверяет, что роль существует в справочнике."""
        if not await self.roles.role_exists(role_id):
            raise InvalidAccountData("Роль с указанным идентификатором отсутствует.")
