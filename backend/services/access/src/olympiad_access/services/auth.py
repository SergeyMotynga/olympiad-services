"""Вход и хранение сессий."""

from asyncio import CancelledError
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from olympiad_access.core.security import hash_token, password_worker, verify_password
from olympiad_access.dto.auth import CurrentAccount, IssuedSession, Principal
from olympiad_access.exceptions.access import (
    Forbidden,
    InvalidAccountData,
    InvalidCredentials,
    LoginRateExceeded,
    RateLimiterUnavailable,
)
from olympiad_access.services.storage import (
    AccessState,
    CredentialsReader,
    SessionsStore,
    Transaction,
)
from olympiad_access.validators.credentials import normalize_login

SESSION_TTL = timedelta(days=7)
LOGIN_WINDOW = 60
LOGIN_LIMIT = 6


class AuthService:
    """Управляет входом, сессиями и текущей ролью."""

    def __init__(
        self,
        transaction: Transaction,
        accounts: CredentialsReader,
        sessions: SessionsStore,
        state: AccessState | None,
    ) -> None:
        self.transaction = transaction
        self.accounts = accounts
        self.sessions = sessions
        self.state = state

    async def login(self, login: str, password: str) -> IssuedSession:
        """Проверяет пароль и создаёт независимую сессию."""
        try:
            normalized_login = normalize_login(login)
        except InvalidAccountData as error:
            raise InvalidCredentials() from error

        with password_worker() as worker:
            if self.state is None:
                raise RateLimiterUnavailable()
            login_key = hash_token(normalized_login)
            attempt_id = token_urlsafe(16)
            try:
                retry_after = await self.state.reserve_login_attempt(
                    login_key, attempt_id, LOGIN_LIMIT, LOGIN_WINDOW
                )
                if retry_after:
                    raise LoginRateExceeded(retry_after)

                async with self.transaction():
                    account = await self.accounts.find_credentials(normalized_login)
                account_id, stored_hash = account if account is not None else (None, None)
                matches = await verify_password(password, stored_hash, worker)
                if account_id is None or not matches:
                    raise InvalidCredentials()
            except (InvalidCredentials, LoginRateExceeded):
                raise
            except (Exception, CancelledError):
                with suppress(RateLimiterUnavailable):
                    await self.state.release_login_attempt(login_key, attempt_id)
                raise
            await self.state.release_login_attempt(login_key, attempt_id)

        token = token_urlsafe(32)
        now = datetime.now(UTC)
        expires_at = now + SESSION_TTL
        async with self.transaction():
            await self.sessions.insert_session(account_id, hash_token(token), now, expires_at)
        return IssuedSession(token, expires_at)

    async def logout(self, token: str) -> None:
        """Отзывает только сессию, которой принадлежит переданный токен."""
        async with self.transaction():
            if not await self.sessions.revoke_session(hash_token(token), datetime.now(UTC)):
                raise InvalidCredentials()

    async def get_principal(
        self, token: str, *, include_operations: bool = True
    ) -> Principal | None:
        return await self.sessions.find_session_account(
            hash_token(token), datetime.now(UTC), include_operations=include_operations
        )

    async def snapshot(self, token: str) -> Principal | None:
        if self.state is None:
            async with self.transaction():
                return await self.get_principal(token)

        async with self.transaction():
            principal = await self.get_principal(token, include_operations=False)
        if principal is None:
            return None
        operations = await self.state.role_permissions(principal.role_id, principal.revision)
        if operations is not None:
            return replace(principal, operations=operations)

        async with self.transaction():
            principal = await self.get_principal(token)
        if principal is not None:
            await self.state.store_role_permissions(
                principal.role_id, principal.revision, principal.operations or ()
            )
        return principal

    async def current_account(self, token: str) -> CurrentAccount:
        principal = await self.snapshot(token)
        if principal is None:
            raise InvalidCredentials()
        return CurrentAccount(
            principal.account_id, principal.login, principal.expires_at, principal.operations or ()
        )

    async def require_operation(self, token: str, operation: str) -> None:
        principal = await self.get_principal(token)
        if principal is None:
            raise InvalidCredentials()
        if operation not in (principal.operations or ()):
            raise Forbidden()
