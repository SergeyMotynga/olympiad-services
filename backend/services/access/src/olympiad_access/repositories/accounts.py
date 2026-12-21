"""Запросы к аккаунтам."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.dto.accounts import AccountRecord
from olympiad_access.models.accounts import Account


class AccountRepository:
    """Запросы к таблице аккаунтов."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def role_is_assigned(self, value: int) -> bool:
        """Проверяет наличие аккаунта с указанной ролью."""
        query = select(Account.id).where(Account.role_id == value).limit(1)
        return (await self.db.execute(query)).scalar_one_or_none() is not None

    async def insert_account(
        self, login: str, password_hash: str, assigned_role: int
    ) -> AccountRecord | None:
        """Добавляет аккаунт, если логин ещё свободен."""
        query = (
            insert(Account)
            .values(login=login, password_hash=password_hash, role_id=assigned_role)
            .on_conflict_do_nothing(index_elements=[Account.login])
            .returning(Account.id, Account.login, Account.role_id)
        )
        row = (await self.db.execute(query)).one_or_none()
        return AccountRecord(*row) if row is not None else None

    async def find_credentials(self, login: str) -> tuple[UUID, str] | None:
        """Возвращает только идентификатор аккаунта и хеш пароля."""
        query = select(Account.id, Account.password_hash).where(Account.login == login)
        row = (await self.db.execute(query)).one_or_none()
        return row._tuple() if row is not None else None

    async def update_role(self, account_id: UUID, value: int) -> AccountRecord | None:
        """Назначает роль существующему аккаунту."""
        query = (
            update(Account)
            .where(Account.id == account_id)
            .values(role_id=value)
            .returning(Account.id, Account.login, Account.role_id)
        )
        row = (await self.db.execute(query)).one_or_none()
        return AccountRecord(*row) if row is not None else None
