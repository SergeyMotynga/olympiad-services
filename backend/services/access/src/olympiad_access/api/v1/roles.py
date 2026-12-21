"""Маршруты справочника ролей и назначений операций."""

from typing import Annotated

from fastapi import APIRouter, Path, Response

from olympiad_access.api.deps import Roles, Token
from olympiad_access.api.errors import account_error
from olympiad_access.api.routes import ProtectedWriteRoute
from olympiad_access.domain.permissions import ADMIN_ONLY, LIST_ROLES, MANAGE_ROLES, registry
from olympiad_access.exceptions.access import AccessError
from olympiad_access.schemas.roles import (
    NewRole,
    PermissionChanges,
    PermissionResponse,
    RoleResponse,
)

router = APIRouter(tags=["Роли"])
writes = APIRouter(tags=["Роли"], route_class=ProtectedWriteRoute)
RolePath = Annotated[int, Path(ge=1, le=32767)]


@router.get("/roles")
@registry.declare(LIST_ROLES, title="Просматривать роли")
async def list_roles_route(service: Roles, token: Token) -> list[RoleResponse]:
    try:
        roles = await service.get_roles(token)
    except AccessError as error:
        raise account_error(error) from error
    return [RoleResponse.model_validate(role) for role in roles]


@writes.post("/roles", status_code=201, name=MANAGE_ROLES)
@registry.declare(MANAGE_ROLES, title="Управлять ролями и правами")
async def create_role(body: NewRole, service: Roles, token: Token) -> RoleResponse:
    try:
        return RoleResponse.model_validate(await service.create_role(token, body.name))
    except AccessError as error:
        raise account_error(error) from error


@router.get("/permissions")
async def list_permissions(service: Roles, token: Token) -> list[PermissionResponse]:
    try:
        records = await service.get_catalog(token)
    except AccessError as error:
        raise account_error(error) from error
    return [
        PermissionResponse(
            code=code, service_code=owner, title=title, assignable=code not in ADMIN_ONLY
        )
        for code, owner, title in records
    ]


@writes.get("/roles/{role_id}/permissions", name=MANAGE_ROLES)
async def get_role_permissions(role_id: RolePath, service: Roles, token: Token) -> tuple[str, ...]:
    try:
        return await service.get_role_permissions(token, role_id)
    except AccessError as error:
        raise account_error(error) from error


@writes.patch("/roles/{role_id}/permissions", name=MANAGE_ROLES)
async def change_permissions(
    role_id: RolePath, body: PermissionChanges, service: Roles, token: Token
) -> tuple[str, ...]:
    try:
        return await service.change_permissions(
            token, role_id, grant=body.grant, revoke=body.revoke
        )
    except AccessError as error:
        raise account_error(error) from error


@writes.put("/roles/{role_id}/permissions/{code}", status_code=204, name=MANAGE_ROLES)
async def grant(role_id: RolePath, code: str, service: Roles, token: Token) -> Response:
    try:
        await service.change_permissions(token, role_id, grant=(code,))
    except AccessError as error:
        raise account_error(error) from error
    return Response(status_code=204)


@writes.delete("/roles/{role_id}/permissions/{code}", status_code=204, name=MANAGE_ROLES)
async def revoke(role_id: RolePath, code: str, service: Roles, token: Token) -> Response:
    try:
        await service.change_permissions(token, role_id, revoke=(code,))
    except AccessError as error:
        raise account_error(error) from error
    return Response(status_code=204)


router.include_router(writes)
