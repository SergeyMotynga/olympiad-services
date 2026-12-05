"""Коды административных операций сервиса доступа."""

from olympiad_contracts.permissions import PermissionRegistry

LIST_ROLES = "roles:list"
MANAGE_ROLES = "roles:manage"
CREATE_ACCOUNT = "accounts:create"
CHANGE_ACCOUNT_ROLE = "accounts:change_role"

ADMIN_ONLY = frozenset((MANAGE_ROLES, CREATE_ACCOUNT, CHANGE_ACCOUNT_ROLE))

registry = PermissionRegistry()
