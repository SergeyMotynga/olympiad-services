"""Проверка контракта клиента Access на настоящем канале gRPC."""

from asyncio import sleep

import grpc
import pytest
from httpx import ASGITransport, AsyncClient

from olympiad_contracts.access_pb2 import (
    CheckAccessRequest,
    CheckAccessResponse,
    RegisterPermissionsRequest,
    RegisterPermissionsResponse,
)
from olympiad_contracts.access_pb2_grpc import add_AccessServiceServicer_to_server
from olympiad_tasks_print.main import create_tasks_app

AUTHOR = "4c54b399-00e5-4f97-adc7-f1bf97ae1659"


class AccessServer:
    def __init__(self) -> None:
        self.operations: set[str] = set()

    async def RegisterPermissions(
        self, request: RegisterPermissionsRequest, context: grpc.aio.ServicerContext
    ) -> RegisterPermissionsResponse:
        assert request.service_code == "tasks"
        assert dict(context.invocation_metadata())["registration-token"] == "test-key"
        self.operations = {entry.code for entry in request.operations}
        return RegisterPermissionsResponse()

    async def CheckAccess(
        self, request: CheckAccessRequest, context: grpc.aio.ServicerContext
    ) -> CheckAccessResponse:
        assert 0 < context.time_remaining() <= 3
        if request.session_token == "timeout":
            await sleep(5)
        if request.session_token == "author" and request.operation in self.operations:
            return CheckAccessResponse(allowed=True, account_id=AUTHOR)
        return CheckAccessResponse(allowed=False)


@pytest.mark.asyncio
async def test_default_app_registers_and_checks_access(
    clean_tasks: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = AccessServer()
    server = grpc.aio.server()
    add_AccessServiceServicer_to_server(service, server)  # type: ignore[no-untyped-call]
    port = server.add_insecure_port("127.0.0.1:0")
    monkeypatch.setenv("ACCESS_GRPC_TARGET", f"127.0.0.1:{port}")
    monkeypatch.setenv("TASKS_REGISTRATION_TOKEN", "test-key")
    await server.start()
    app = create_tasks_app()
    try:
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            body = {"statement": "Задача", "answer": "1"}
            headers = {"Authorization": "Bearer author"}
            created = await client.post("/tasks", headers=headers, json=body)
            assert created.status_code == 201
            assert created.json()["author_id"] == AUTHOR
            assert service.operations == {
                "tasks:list",
                "tasks:create",
                "tasks:update",
                "tasks:print",
            }
            for token, status in (("other", 404), ("timeout", 503)):
                response = await client.post(
                    "/tasks", headers={"Authorization": f"Bearer {token}"}, json=body
                )
                assert response.status_code == status
            assert (await client.get("/tasks", headers=headers)).json() == [created.json()]
            await server.stop(0)
            assert (await client.get("/tasks", headers=headers)).status_code == 503
    finally:
        await server.stop(0)
