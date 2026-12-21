"""Каталог операций и назначения ролям в PostgreSQL."""

from collections.abc import Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.domain.roles import ADMIN_ROLE
from olympiad_access.models.accounts import Permission, RetiredPermission, Role, RolePermission
from olympiad_contracts.permissions import Operation


class PermissionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def register(self, service: str, operations: Sequence[Operation]) -> None:
        if operations:
            await self.db.scalar(select(Role.id).where(Role.code == ADMIN_ROLE).with_for_update())
        codes = [op.code for op in operations]
        retired = set(
            await self.db.scalars(
                select(RetiredPermission.code).where(RetiredPermission.code.in_(codes))
            )
        )
        catalog_changed = False
        for operation in operations:
            if operation.code in retired:
                continue
            insertion = insert(Permission).values(
                code=operation.code, service_code=service, title=operation.title
            )
            added = await self.db.scalar(
                insertion.on_conflict_do_nothing().returning(Permission.code)
            )
            if added is not None:
                catalog_changed = True
            else:
                await self.db.execute(
                    update(Permission)
                    .where(Permission.code == operation.code, Permission.service_code == service)
                    .values(title=operation.title)
                )

        if catalog_changed:
            await self.bump_admin()

    async def list_catalog(self) -> list[tuple[str, str, str]]:
        rows = await self.db.execute(
            select(Permission.code, Permission.service_code, Permission.title).order_by(
                Permission.code
            )
        )
        return [row._tuple() for row in rows]

    async def existing_codes(self, codes: set[str]) -> set[str]:
        if not codes:
            return set()
        query = select(Permission.code).where(Permission.code.in_(codes))
        return set(await self.db.scalars(query))

    async def codes(self, role_id: int, role_code: str) -> tuple[str, ...]:
        query = select(Permission.code)
        if role_code != ADMIN_ROLE:
            query = query.join(RolePermission).where(RolePermission.role_id == role_id)
        return tuple(await self.db.scalars(query.order_by(Permission.code)))

    async def update_grants(self, role_id: int, *, grant: set[str], revoke: set[str]) -> None:
        added = removed = None
        if grant:
            query = (
                insert(RolePermission)
                .values([{"role_id": role_id, "permission_code": code} for code in sorted(grant)])
                .on_conflict_do_nothing()
                .returning(RolePermission.permission_code)
            )
            added = await self.db.scalar(query)
        if revoke:
            removed = await self.db.scalar(
                delete(RolePermission)
                .where(
                    RolePermission.role_id == role_id, RolePermission.permission_code.in_(revoke)
                )
                .returning(RolePermission.permission_code)
            )
        if added is not None or removed is not None:
            await self.db.execute(
                update(Role)
                .where(Role.id == role_id)
                .values(permissions_revision=Role.permissions_revision + 1)
            )

    async def bump_admin(self) -> None:
        await self.db.execute(
            update(Role)
            .where(Role.code == ADMIN_ROLE)
            .values(permissions_revision=Role.permissions_revision + 1)
        )

    async def retire(self, service: str, code: str) -> int:
        await self.db.scalar(select(Role.id).where(Role.code == ADMIN_ROLE).with_for_update())
        owned = await self.db.scalar(
            select(Permission.code)
            .where(Permission.code == code, Permission.service_code == service)
            .with_for_update()
        )
        if not owned:
            return 0
        self.db.add(RetiredPermission(code=code))
        await self.db.execute(delete(RolePermission).where(RolePermission.permission_code == code))
        await self.db.execute(delete(Permission).where(Permission.code == code))
        await self.db.execute(
            update(Role).values(permissions_revision=Role.permissions_revision + 1)
        )
        return 1
