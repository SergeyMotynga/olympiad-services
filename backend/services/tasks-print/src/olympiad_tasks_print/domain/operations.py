"""Коды операций каталога и печати."""

from olympiad_contracts.permissions import PermissionRegistry

registry = PermissionRegistry()

LIST_TASKS = "tasks:list"
CREATE_TASK = "tasks:create"
UPDATE_TASK = "tasks:update"
PRINT_SHEETS = "tasks:print"
RESOLVE_SHEET = "submissions:list"
