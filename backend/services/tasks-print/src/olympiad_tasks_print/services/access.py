from typing import Protocol
from uuid import UUID

from olympiad_tasks_print.exceptions.tasks import AccessDenied, AccessUnavailable


class AccessChecker(Protocol):
    """Получает решение внешнего сервиса доступа для токена и операции."""

    async def __call__(self, token: str, operation: str, /) -> UUID | None: ...


class AuthorizationService:
    """Переводит решение сервиса доступа в результат защищённого сценария."""

    def __init__(self, checker: AccessChecker | None) -> None:
        self.checker = checker

    async def require(self, token: str, operation: str) -> UUID:
        if self.checker is None:
            raise AccessUnavailable()
        account_id = await self.checker(token, operation)
        if account_id is None:
            raise AccessDenied()
        return account_id
