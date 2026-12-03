"""Точка входа сервиса «Задачи и печать»."""

from fastapi import FastAPI

from olympiad_runtime.app import create_app
from olympiad_tasks_print.api.errors import register_handlers
from olympiad_tasks_print.api.v1.printing import router as printing_router
from olympiad_tasks_print.api.v1.tasks import router as tasks_router
from olympiad_tasks_print.services.access import AccessChecker


def create_tasks_app(access_checker: AccessChecker | None = None) -> FastAPI:
    """Собирает приложение с переданным клиентом сервиса доступа."""
    app = create_app("Задачи и печать")
    app.state.access_checker = access_checker
    register_handlers(app)
    app.include_router(tasks_router)
    app.include_router(printing_router)
    return app


app = create_tasks_app()
