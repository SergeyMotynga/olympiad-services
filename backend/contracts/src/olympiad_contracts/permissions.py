"""Собирает описания операций сервиса для регистрации."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Operation:
    code: str
    title: str


class PermissionRegistry:
    def __init__(self) -> None:
        self._operations: dict[str, Operation] = {}

    def declare[F](self, code: str, *, title: str) -> Callable[[F], F]:
        """Объявляет код и название рядом с обработчиком."""

        def decorate(handler: F) -> F:
            operation = Operation(code, title)
            if code in self._operations and self._operations[code] != operation:
                raise ValueError(f"Разные описания операции {code}.")
            self._operations[code] = operation
            return handler

        return decorate

    def declarations(self) -> tuple[Operation, ...]:
        """Возвращает объявления для передачи сервису доступа."""
        return tuple(self._operations.values())
