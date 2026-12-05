"""Запросы к справочнику ролей."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.dto.accounts import RoleRecord
from olympiad_access.models.accounts import Role


class RoleRepository:
    """Запросы к справочнику ролей."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def lock_role_id(self, code: str) -> int:
        """Находит и блокирует роль на время создания первого администратора."""
        query = select(Role.id).where(Role.code == code).with_for_update()
        return (await self.db.execute(query)).scalar_one()

    async def role_exists(self, role_id: int) -> bool:
        """Проверяет наличие роли по идентификатору."""
        return await self.db.get(Role, role_id) is not None

    async def list_roles(self) -> Sequence[RoleRecord]:
        """Читает справочник ролей."""
        roles = await self.db.scalars(select(Role).order_by(Role.id))
        return [RoleRecord(role.id, role.code, role.name) for role in roles]

    async def create(self, code: str, name: str) -> RoleRecord | None:
        query = (
            insert(Role)
            .values(code=code, name=name)
            .on_conflict_do_nothing()
            .returning(Role.id, Role.code, Role.name)
        )
        row = (await self.db.execute(query)).one_or_none()
        return RoleRecord(*row) if row is not None else None

    async def get_code(self, role_id: int) -> str | None:
        return (
            await self.db.execute(select(Role.code).where(Role.id == role_id))
        ).scalar_one_or_none()

    async def lock_code(self, role_id: int) -> str | None:
        query = select(Role.code).where(Role.id == role_id).with_for_update()
        return (await self.db.execute(query)).scalar_one_or_none()
