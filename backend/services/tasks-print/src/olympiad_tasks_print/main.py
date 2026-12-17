"""Точка входа сервиса «Задачи и печать»."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from os import environ, getenv

import grpc
from fastapi import FastAPI, Request, Response
from redis.asyncio import Redis
from starlette.middleware.base import RequestResponseEndpoint

from olympiad_runtime.api import readiness_router
from olympiad_runtime.app import lifespan
from olympiad_tasks_print.api.access_rpc import GrpcAccessChecker
from olympiad_tasks_print.api.errors import register_handlers
from olympiad_tasks_print.api.v1.printing import router as printing_router
from olympiad_tasks_print.api.v1.tasks import router as tasks_router
from olympiad_tasks_print.repositories.pdf_cache import RedisPdfCache
from olympiad_tasks_print.services.access import AccessChecker
from olympiad_tasks_print.services.storage import PdfCache


def create_tasks_app(
    access_checker: AccessChecker | None = None, *, pdf_cache: PdfCache | None = None
) -> FastAPI:
    """Собирает приложение и управляет соединением с кешем."""

    @asynccontextmanager
    async def tasks_lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with lifespan(app), AsyncExitStack() as stack:
            app.state.access_checker = access_checker
            target = getenv("ACCESS_GRPC_TARGET")
            if access_checker is None and target:
                channel = await stack.enter_async_context(grpc.aio.insecure_channel(target))
                checker = GrpcAccessChecker(channel)
                await checker.register(environ["TASKS_REGISTRATION_TOKEN"])
                app.state.access_checker = checker

            app.state.pdf_cache = pdf_cache
            redis_url = getenv("TASKS_PRINT_REDIS_URL")
            if pdf_cache is None and redis_url:
                redis = await stack.enter_async_context(
                    Redis.from_url(redis_url, socket_connect_timeout=1, socket_timeout=1)
                )
                app.state.pdf_cache = RedisPdfCache(redis)
            yield

    app = FastAPI(title="Задачи и печать", lifespan=tasks_lifespan)
    app.include_router(readiness_router)

    @app.middleware("http")
    async def disable_http_caching(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    register_handlers(app)
    app.include_router(tasks_router)
    app.include_router(printing_router)
    return app


app = create_tasks_app()
