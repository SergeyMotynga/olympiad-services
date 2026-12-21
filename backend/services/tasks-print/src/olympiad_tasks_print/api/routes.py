"""Проверка прав перед ответом об ошибке в защищённом запросе."""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from olympiad_tasks_print.api.deps import bearer, get_authorization, require_token
from olympiad_tasks_print.domain.operations import LIST_TASKS, PRINT_SHEETS


class ProtectedTaskRoute(APIRoute):
    """Имя маршрута содержит код операции, нужный для проверки прав."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_request(request: Request) -> Response:
            try:
                return await handle(request)
            except (RequestValidationError, HTTPException) as error:
                if isinstance(error, HTTPException) and error.status_code != 400:
                    raise
                token = require_token(await bearer(request))
                await get_authorization(request).require(token, self.name)
                if self.name == PRINT_SHEETS and request.method == "POST":
                    await get_authorization(request).require(token, LIST_TASKS)
                raise

        return handle_request
