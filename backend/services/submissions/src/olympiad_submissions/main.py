from asyncio import BoundedSemaphore, timeout
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from os import environ, getenv

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from olympiad_contracts.channel import access_channel
from olympiad_runtime.api import readiness_router
from olympiad_runtime.app import lifespan
from olympiad_submissions.api.access import Access
from olympiad_submissions.api.printing import Printing
from olympiad_submissions.api.routes import router
from olympiad_submissions.services.errors import Conflict, Invalid, Unavailable


@asynccontextmanager
async def startup(app: FastAPI) -> AsyncIterator[None]:
    async with lifespan(app), AsyncExitStack() as stack:
        app.state.clock = lambda: datetime.now(UTC)
        app.state.uploads = BoundedSemaphore(4)
        app.state.decoders = stack.enter_context(ThreadPoolExecutor(max_workers=2))
        app.state.check = None
        client = await stack.enter_async_context(
            httpx.AsyncClient(
                base_url=getenv("TASKS_PRINT_URL", "http://127.0.0.1:8002"), timeout=4
            )
        )
        app.state.resolve = Printing(client)
        target = getenv("ACCESS_GRPC_TARGET")

        async def dependencies_ready() -> bool:
            if not target or not app.state.check:
                return False
            try:
                async with timeout(1.5):
                    await app.state.check("", "submissions:list")
                    return (await client.get("/ready")).status_code == 200
            except (TimeoutError, httpx.HTTPError, Unavailable):
                return False

        app.state.dependencies_ready = dependencies_ready
        if target:
            channel = await stack.enter_async_context(access_channel(target))
            checker = Access(channel)
            await checker.register(environ["SUBMISSIONS_REGISTRATION_TOKEN"])
            app.state.check = checker
        yield


app = FastAPI(title="Приём бланков", lifespan=startup)
app.include_router(readiness_router)
app.include_router(router)


@app.middleware("http")
async def prevent_caching(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Invalid)
@app.exception_handler(Conflict)
@app.exception_handler(Unavailable)
async def error_response(request: Request, error: Exception) -> JSONResponse:
    status = {Invalid: 422, Conflict: 409, Unavailable: 503}
    return JSONResponse({"detail": str(error)}, status_code=status[type(error)])
