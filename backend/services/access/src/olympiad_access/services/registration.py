"""Принимает декларации операций сервисов."""

from collections.abc import Sequence
from re import fullmatch

from olympiad_access.exceptions.access import InvalidAccountData
from olympiad_access.services.storage import RegistrationStore, Transaction
from olympiad_contracts.permissions import Operation


class CatalogRegistration:
    def __init__(self, transaction: Transaction, store: RegistrationStore) -> None:
        self.transaction = transaction
        self.store = store

    async def register(self, service: str, entries: Sequence[Operation]) -> None:
        catalogue = [Operation(item.code, item.title.strip()) for item in entries]
        if len(catalogue) > 200 or len({item.code for item in catalogue}) != len(catalogue):
            raise InvalidAccountData("Некорректный список операций.")
        if any(
            len(item.code) > 100
            or not 1 <= len(item.title) <= 160
            or chr(0) in item.title
            or not fullmatch(r"[a-z][a-z0-9_-]*:[a-z][a-z0-9_]*", item.code)
            or (service != "access" and not item.code.startswith(service + ":"))
            for item in catalogue
        ):
            raise InvalidAccountData("Некорректная операция.")
        async with self.transaction():
            await self.store.register(service, catalogue)
