"""Собирает сценарии доступа поверх одной сессии SQLAlchemy."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.repositories.accounts import AccountRepository
from olympiad_access.repositories.permissions import PermissionRepository
from olympiad_access.repositories.roles import RoleRepository
from olympiad_access.repositories.sessions import SessionRepository
from olympiad_access.services.access import AccessService
from olympiad_access.services.accounts import AccountService
from olympiad_access.services.auth import AuthService
from olympiad_access.services.registration import CatalogRegistration
from olympiad_access.services.roles import RoleService
from olympiad_access.services.storage import AccessState


@dataclass(frozen=True)
class AccessServices:
    auth: AuthService
    accounts: AccountService
    roles: RoleService
    access: AccessService


def build_services(db: AsyncSession, state: AccessState | None = None) -> AccessServices:
    """Привязывает репозитории и транзакции к сессии текущего запроса."""
    accounts = AccountRepository(db)
    roles = RoleRepository(db)
    auth = AuthService(db.begin, accounts, SessionRepository(db), state)
    return AccessServices(
        auth,
        AccountService(db.begin, accounts, roles, auth),
        RoleService(db.begin, roles, auth, PermissionRepository(db)),
        AccessService(auth),
    )


def build_registration(db: AsyncSession) -> CatalogRegistration:
    return CatalogRegistration(db.begin, PermissionRepository(db))
