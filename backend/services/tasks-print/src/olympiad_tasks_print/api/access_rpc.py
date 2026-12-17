"""Клиент внутреннего API доступа для локального стенда."""

from uuid import UUID

import grpc

from olympiad_contracts.access_pb2 import (
    CheckAccessRequest,
    PermissionDeclaration,
    RegisterPermissionsRequest,
)
from olympiad_contracts.access_pb2_grpc import AccessServiceStub
from olympiad_tasks_print.domain.operations import registry
from olympiad_tasks_print.exceptions.tasks import AccessUnavailable


class GrpcAccessChecker:
    def __init__(self, channel: grpc.aio.Channel) -> None:
        self.stub = AccessServiceStub(channel)  # type: ignore[no-untyped-call]

    async def register(self, token: str) -> None:
        operations = [
            PermissionDeclaration(code=entry.code, title=entry.title)
            for entry in registry.declarations()
        ]
        await self.stub.RegisterPermissions(
            RegisterPermissionsRequest(service_code="tasks", operations=operations),
            metadata=(("registration-token", token),),
            timeout=10,
            wait_for_ready=True,
        )

    async def __call__(self, token: str, operation: str) -> UUID | None:
        try:
            result = await self.stub.CheckAccess(
                CheckAccessRequest(session_token=token, operation=operation), timeout=2
            )
            return UUID(result.account_id) if result.allowed else None
        except (grpc.RpcError, ValueError) as error:
            raise AccessUnavailable() from error
