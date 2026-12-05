from pathlib import Path
from subprocess import run

import grpc
import pytest
from httpx import ASGITransport, AsyncClient

from olympiad_access.main import app
from olympiad_contracts.access_pb2 import CheckAccessRequest
from olympiad_contracts.access_pb2_grpc import AccessServiceStub


def issue_certificates(directory: Path) -> None:
    def openssl(*args: str) -> None:
        run(["openssl", *args], cwd=directory, check=True, capture_output=True)

    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=Access test CA",
        "-keyout",
        "ca.key",
        "-out",
        "ca.crt",
    )
    for name in ("server", "client"):
        openssl(
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
            "-keyout",
            f"{name}.key",
            "-out",
            f"{name}.csr",
        )
        openssl(
            "x509",
            "-req",
            "-in",
            f"{name}.csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-days",
            "1",
            "-copy_extensions",
            "copy",
            "-out",
            f"{name}.crt",
        )


@pytest.mark.asyncio
async def test_grpc_requires_client_certificate(
    tmp_path: Path,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    admin_account: tuple[str, str],
) -> None:
    issue_certificates(tmp_path)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("ACCESS_GRPC_ADDRESS", "127.0.0.1:0")
    for setting, filename in (
        ("ACCESS_GRPC_CERT", "server.crt"),
        ("ACCESS_GRPC_KEY", "server.key"),
        ("ACCESS_GRPC_CLIENT_CA", "ca.crt"),
    ):
        monkeypatch.setenv(setting, str(tmp_path / filename))
    ca = (tmp_path / "ca.crt").read_bytes()
    client = grpc.ssl_channel_credentials(
        ca, (tmp_path / "client.key").read_bytes(), (tmp_path / "client.crt").read_bytes()
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        login, password = admin_account
        session = await http.post("/auth/login", json={"login": login, "password": password})
        assert session.status_code == 200
        grpc_request = CheckAccessRequest(
            session_token=session.json()["access_token"], operation="tasks:print"
        )
        target = f"localhost:{app.state.access_grpc_port}"
        async with grpc.aio.secure_channel(target, client) as channel:
            reply = await AccessServiceStub(channel).CheckAccess(  # type: ignore[no-untyped-call]
                grpc_request, timeout=3
            )
            assert reply.allowed
        async with grpc.aio.secure_channel(target, grpc.ssl_channel_credentials(ca)) as channel:
            with pytest.raises(grpc.aio.AioRpcError) as failure:
                await AccessServiceStub(channel).CheckAccess(  # type: ignore[no-untyped-call]
                    grpc_request, timeout=3
                )
            assert failure.value.code() == grpc.StatusCode.UNAVAILABLE
