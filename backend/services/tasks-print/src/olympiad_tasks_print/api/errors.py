from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from olympiad_tasks_print.exceptions.tasks import (
    AccessDenied,
    AccessUnavailable,
    InvalidPrintSelection,
    PrintSetConflict,
    PrintSetNotFound,
    TaskDeleted,
    TaskNotFound,
)
from olympiad_tasks_print.services.renders import RenderQueueFull


def register_handlers(app: FastAPI) -> None:
    """Возвращает одинаковый 404 для запрещённых и отсутствующих ресурсов."""
    app.add_exception_handler(RenderQueueFull, busy)
    app.add_exception_handler(404, access_denied)
    app.add_exception_handler(AccessDenied, access_denied)
    app.add_exception_handler(TaskNotFound, access_denied)
    app.add_exception_handler(PrintSetConflict, print_set_conflict)
    app.add_exception_handler(PrintSetNotFound, access_denied)
    app.add_exception_handler(AccessUnavailable, access_unavailable)
    app.add_exception_handler(TaskDeleted, task_deleted)
    app.add_exception_handler(InvalidPrintSelection, invalid_print_selection)


async def access_denied(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Not Found"}, status_code=404)


async def access_unavailable(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Сервис доступа недоступен."}, status_code=503)


async def task_deleted(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Задача удалена."}, status_code=410)


async def invalid_print_selection(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=422)


async def print_set_conflict(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "С этим ключом уже выдан другой комплект."}, status_code=409)


async def busy(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse(
        {"detail": "Очередь печати заполнена. Повторите попытку."},
        status_code=503,
        headers={"Retry-After": "2"},
    )
