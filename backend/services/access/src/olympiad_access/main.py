"""Точка входа сервиса «Доступ и роли»."""

from asyncio import CancelledError, create_task, sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from logging import getLogger

import grpc
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.exceptions import HTTPException as StarletteHTTPException

from olympiad_access.api.errors import public_http_error, request_validation_error
from olympiad_access.api.grpc import serve_access
from olympiad_access.api.router import api_router
from olympiad_access.core.config import AccessSettings
from olympiad_access.repositories.login_attempts import LoginAttemptRepository
from olympiad_runtime.app import create_app, lifespan


async def prune_login_attempts(engine: AsyncEngine) -> None:
    while True:
        await sleep(60)
        try:
            async with AsyncSession(engine) as db, db.begin():
                await LoginAttemptRepository(db).prune(datetime.now(UTC))
        except SQLAlchemyError:
            getLogger(__name__).exception("Не удалось удалить истёкшие окна входа.")


def grpc_credentials(settings: AccessSettings) -> grpc.ServerCredentials | None:
    cert, key, ca = (
        settings.access_grpc_cert,
        settings.access_grpc_key,
        settings.access_grpc_client_ca,
    )
    if cert is None or key is None or ca is None:
        return None
    return grpc.ssl_server_credentials(
        [(key.read_bytes(), cert.read_bytes())],
        root_certificates=ca.read_bytes(),
        require_client_auth=True,
    )


@asynccontextmanager
async def access_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Запускает HTTP и внутренний gRPC с общим пулом PostgreSQL."""
    async with lifespan(app):
        settings = AccessSettings()
        engine: AsyncEngine = app.state.database
        cleanup = create_task(prune_login_attempts(engine))
        try:
            if address := settings.access_grpc_address:
                async with serve_access(
                    engine, address, credentials=grpc_credentials(settings)
                ) as port:
                    app.state.access_grpc_port = port
                    yield
            else:
                yield
        finally:
            cleanup.cancel()
            with suppress(CancelledError):
                await cleanup


app = create_app("Доступ и роли", app_lifespan=access_lifespan)
app.exception_handler(StarletteHTTPException)(public_http_error)
app.exception_handler(RequestValidationError)(request_validation_error)
app.include_router(api_router)
