"""Внутренний gRPC-интерфейс сервиса доступа."""

from asyncio import timeout
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from re import fullmatch
from secrets import compare_digest

import grpc
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from olympiad_access.exceptions.access import InvalidAccountData
from olympiad_access.services.storage import AccessState
from olympiad_access.wiring import build_registration, build_services
from olympiad_contracts.access_pb2 import (
    CheckAccessRequest,
    CheckAccessResponse,
    RegisterPermissionsRequest,
    RegisterPermissionsResponse,
)
from olympiad_contracts.access_pb2_grpc import add_AccessServiceServicer_to_server
from olympiad_contracts.permissions import Operation


class AccessServicer:
    def __init__(
        self, engine: AsyncEngine, registration_tokens: Mapping[str, str], state: AccessState | None
    ) -> None:
        self.engine = engine
        self.registration_tokens = registration_tokens
        self.state = state

    async def CheckAccess(
        self, request: CheckAccessRequest, context: grpc.aio.ServicerContext
    ) -> CheckAccessResponse:
        try:
            async with timeout(3), AsyncSession(self.engine) as db:
                account_id = await build_services(db, self.state).access.check_access(
                    request.session_token, request.operation
                )
        except (SQLAlchemyError, OSError, TimeoutError):
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Сервис доступа недоступен.")
            raise
        if account_id is None:
            return CheckAccessResponse(allowed=False)
        return CheckAccessResponse(allowed=True, account_id=str(account_id))

    async def RegisterPermissions(
        self, request: RegisterPermissionsRequest, context: grpc.aio.ServicerContext
    ) -> RegisterPermissionsResponse:
        service = request.service_code
        if service in {"access", "accounts", "roles"} or not fullmatch(
            r"[a-z][a-z0-9_-]{1,31}", service
        ):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Некорректный сервис.")
        if not self._may_register(service, context):
            await context.abort(grpc.StatusCode.PERMISSION_DENIED, "Неизвестный владелец операций.")
        operations = [Operation(item.code, item.title) for item in request.operations]
        try:
            async with timeout(3), AsyncSession(self.engine) as db:
                await build_registration(db).register(service, operations)
        except InvalidAccountData as error:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
            raise
        except (SQLAlchemyError, OSError, TimeoutError):
            await context.abort(grpc.StatusCode.UNAVAILABLE, "Каталог операций недоступен.")
            raise
        return RegisterPermissionsResponse()

    def _may_register(self, service: str, context: grpc.aio.ServicerContext) -> bool:
        identity_key = context.peer_identity_key()
        if identity_key is not None:
            # При mTLS имя сервиса берётся из сертификата доверенного клиента.
            return service.encode("ascii") in context.auth_context().get("x509_common_name", ())
        supplied = dict(context.invocation_metadata()).get("registration-token")
        expected = self.registration_tokens.get(service)
        return bool(
            expected
            and isinstance(supplied, str)
            and compare_digest(supplied.encode(), expected.encode())
        )


@asynccontextmanager
async def serve_access(
    engine: AsyncEngine,
    address: str,
    *,
    credentials: grpc.ServerCredentials | None = None,
    registration_tokens: Mapping[str, str] | None = None,
    state: AccessState | None = None,
) -> AsyncIterator[int]:
    server = grpc.aio.server()
    try:
        servicer = AccessServicer(engine, registration_tokens or {}, state)
        add_AccessServiceServicer_to_server(servicer, server)  # type: ignore[no-untyped-call]
        port = (
            server.add_secure_port(address, credentials)
            if credentials is not None
            else server.add_insecure_port(address)
        )
        await server.start()
        yield port
    finally:
        await server.stop(grace=3)
