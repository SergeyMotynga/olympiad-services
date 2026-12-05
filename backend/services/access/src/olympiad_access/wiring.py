"""Собирает сценарии доступа поверх одной сессии SQLAlchemy."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.repositories.accounts import AccountRepository
from olympiad_access.repositories.login_attempts import LoginAttemptRepository
from olympiad_access.repositories.roles import RoleRepository
from olympiad_access.repositories.sessions import SessionRepository
from olympiad_access.services.access import AccessService
from olympiad_access.services.accounts import AccountService
from olympiad_access.services.auth import AuthService
from olympiad_access.services.roles import RoleService


@dataclass(frozen=True)
class AccessServices:
    auth: AuthService
    accounts: AccountService
    roles: RoleService
    access: AccessService


def build_services(db: AsyncSession) -> AccessServices:
    """Привязывает репозитории и транзакции к сессии текущего запроса."""
    accounts = AccountRepository(db)
    roles = RoleRepository(db)
    auth = AuthService(db.begin, accounts, SessionRepository(db), LoginAttemptRepository(db))
    return AccessServices(
        auth,
        AccountService(db.begin, accounts, roles, auth),
        RoleService(db.begin, roles, auth),
        AccessService(auth),
    )
