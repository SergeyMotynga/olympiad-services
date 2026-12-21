from uuid import UUID

import grpc

from olympiad_contracts.access_pb2 import (
    CheckAccessRequest,
    PermissionDeclaration,
    RegisterPermissionsRequest,
)
from olympiad_contracts.access_pb2_grpc import AccessServiceStub
from olympiad_contracts.permissions import PermissionRegistry
from olympiad_submissions.services.errors import Unavailable

registry = PermissionRegistry()


class Access:
    def __init__(self, channel: grpc.aio.Channel) -> None:
        self.stub = AccessServiceStub(channel)  # type: ignore[no-untyped-call]

    async def register(self, token: str) -> None:
        await self.stub.RegisterPermissions(
            RegisterPermissionsRequest(
                service_code="submissions",
                operations=[
                    PermissionDeclaration(code=entry.code, title=entry.title)
                    for entry in registry.declarations()
                ],
            ),
            metadata=(("registration-token", token),),
            timeout=10,
            wait_for_ready=True,
        )

    async def __call__(self, token: str, operation: str) -> UUID | None:
        try:
            response = await self.stub.CheckAccess(
                CheckAccessRequest(session_token=token, operation=operation), timeout=2
            )
            return UUID(response.account_id) if response.allowed else None
        except (grpc.RpcError, ValueError) as exc:
            raise Unavailable("Сервис доступа недоступен.") from exc
