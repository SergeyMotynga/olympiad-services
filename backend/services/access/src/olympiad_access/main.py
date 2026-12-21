"""Точка входа сервиса «Доступ и роли»."""

from asyncio import CancelledError, Task, create_task, sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from logging import getLogger

import grpc
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.exceptions import HTTPException as StarletteHTTPException

from olympiad_access.api.errors import public_http_error, request_validation_error
from olympiad_access.api.grpc import serve_access
from olympiad_access.api.router import api_router
from olympiad_access.core.config import AccessSettings
from olympiad_access.domain.permissions import registry
from olympiad_access.repositories.redis_state import RedisAccessState
from olympiad_access.services.maintenance import cleaning_sessions
from olympiad_access.wiring import build_registration
from olympiad_runtime.app import create_app, lifespan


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


async def register_catalog(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as db:
        await build_registration(db).register("access", registry.declarations())


async def retry_registration(engine: AsyncEngine) -> None:
    while True:
        await sleep(2)
        try:
            await register_catalog(engine)
        except (SQLAlchemyError, OSError):
            continue
        return


@asynccontextmanager
async def registering_catalog(engine: AsyncEngine) -> AsyncIterator[None]:
    retry: Task[None] | None = None
    try:
        try:
            await register_catalog(engine)
        except (SQLAlchemyError, OSError):
            getLogger(__name__).exception("Каталог операций недоступен. Повторяем регистрацию.")
            retry = create_task(retry_registration(engine))
        yield
    finally:
        if retry is not None:
            retry.cancel()
            with suppress(CancelledError):
                await retry


@asynccontextmanager
async def access_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Запускает HTTP и внутренний gRPC с общим пулом PostgreSQL."""
    async with lifespan(app):
        settings = AccessSettings()
        engine: AsyncEngine = app.state.database
        async with (
            registering_catalog(engine),
            cleaning_sessions(engine),
            Redis.from_url(
                settings.access_redis_url.get_secret_value(),
                decode_responses=True,
                socket_connect_timeout=0.25,
                socket_timeout=0.25,
                retry=Retry(NoBackoff(), 0),
            ) as redis,
        ):
            state = RedisAccessState(redis)
            app.state.access_state = state
            if address := settings.access_grpc_address:
                async with serve_access(
                    engine,
                    address,
                    credentials=grpc_credentials(settings),
                    state=state,
                    registration_tokens={
                        name: token.get_secret_value()
                        for name, token in settings.access_registration_tokens.items()
                    },
                ) as port:
                    app.state.access_grpc_port = port
                    yield
            else:
                yield


app = create_app("Доступ и роли", app_lifespan=access_lifespan)
app.exception_handler(StarletteHTTPException)(public_http_error)
app.exception_handler(RequestValidationError)(request_validation_error)
app.include_router(api_router)
