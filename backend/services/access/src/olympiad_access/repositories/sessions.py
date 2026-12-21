"""Запросы к сессиям входа."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import String, delete, func, or_, select, type_coerce, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from olympiad_access.domain.roles import ADMIN_ROLE
from olympiad_access.dto.auth import Principal
from olympiad_access.models.accounts import Account, Permission, Role, RolePermission, Session


def _active_session(token_hash: bytes, now: datetime) -> tuple[ColumnElement[bool], ...]:
    """Ограничения для поиска действующей сессии."""
    return (
        Session.token_hash == token_hash,
        Session.revoked_at.is_(None),
        Session.expires_at > now,
    )


class SessionRepository:
    """Запросы к сессиям входа."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def insert_session(
        self,
        account_id: UUID,
        token_hash: bytes,
        created_at: datetime,
        expires_at: datetime,
    ) -> None:
        """Добавляет сессию в текущей транзакции."""
        self.db.add(
            Session(
                account_id=account_id,
                token_hash=token_hash,
                created_at=created_at,
                expires_at=expires_at,
            )
        )

    async def revoke_session(self, token_hash: bytes, now: datetime) -> bool:
        """Отзывает одну действующую сессию."""
        query = (
            update(Session)
            .where(*_active_session(token_hash, now))
            .values(revoked_at=now)
            .returning(Session.id)
        )
        return (await self.db.execute(query)).scalar_one_or_none() is not None

    async def find_session_account(
        self,
        token_hash: bytes,
        now: datetime,
        *,
        include_operations: bool,
    ) -> Principal | None:
        columns = (
            Account.id,
            Role.id,
            Role.permissions_revision,
            Account.login,
            Session.expires_at,
        )
        operations = (
            select(func.array_agg(Permission.code))
            .where(
                or_(
                    Role.code == ADMIN_ROLE,
                    select(RolePermission.permission_code)
                    .where(
                        RolePermission.permission_code == Permission.code,
                        RolePermission.role_id == Role.id,
                    )
                    .correlate(Role, Permission)
                    .exists(),
                )
            )
            .correlate(Role)
            .scalar_subquery()
        )
        shaped = (
            select(*columns, type_coerce(operations, ARRAY(String())))
            if include_operations
            else select(*columns)
        )
        query = (
            shaped.select_from(Session)
            .join(Account, Account.id == Session.account_id)
            .join(Role, Role.id == Account.role_id)
            .where(*_active_session(token_hash, now))
        )
        row = (await self.db.execute(query)).one_or_none()
        if row is None:
            return None
        return Principal(
            row[0],
            row[1],
            row[2],
            row[3],
            row[4],
            tuple(sorted(row[5] or ())) if include_operations else None,
        )

    async def purge(self, before: datetime, limit: int) -> int:
        expired = (
            select(Session.id)
            .where(Session.expires_at <= before)
            .order_by(Session.expires_at, Session.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        deleted = await self.db.scalars(
            delete(Session).where(Session.id.in_(expired)).returning(Session.id)
        )
        return len(deleted.all())
