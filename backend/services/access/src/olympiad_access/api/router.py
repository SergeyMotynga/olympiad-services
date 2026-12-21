"""Объединяет HTTP-маршруты сервиса доступа."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from olympiad_access.api.v1.accounts import router as accounts_router
from olympiad_access.api.v1.auth import page_router
from olympiad_access.api.v1.auth import router as auth_router
from olympiad_access.api.v1.roles import router as roles_router
from olympiad_runtime.services.readiness import is_database_ready

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(accounts_router)
api_router.include_router(roles_router)
api_router.include_router(page_router)


@api_router.get("/ready/login")
async def login_readiness(request: Request) -> JSONResponse:
    state = request.app.state.access_state
    if not await is_database_ready(request.app.state.database) or not await state.login_ready():
        return JSONResponse({"status": "not_ready"}, status_code=503)
    return JSONResponse({"status": "ready"})
