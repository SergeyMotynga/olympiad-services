"""Вход и хранение сессий."""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

from olympiad_access.core.security import hash_token, password_worker, verify_password
from olympiad_access.domain.permissions import allowed_operations, allows_operation
from olympiad_access.domain.roles import RoleCode
from olympiad_access.dto.auth import CurrentAccount, IssuedSession, Principal
from olympiad_access.exceptions.access import (
    Forbidden,
    InvalidAccountData,
    InvalidCredentials,
    LoginRateExceeded,
)
from olympiad_access.services.storage import (
    CredentialsReader,
    LoginAttemptsStore,
    SessionsStore,
    Transaction,
)
from olympiad_access.validators.credentials import normalize_login

SESSION_TTL = timedelta(days=7)
LOGIN_WINDOW = timedelta(minutes=1)
LOGIN_LIMIT = 6


class AuthService:
    """Управляет входом, сессиями и текущей ролью."""

    def __init__(
        self,
        transaction: Transaction,
        accounts: CredentialsReader,
        sessions: SessionsStore,
        login_attempts: LoginAttemptsStore,
    ) -> None:
        self.transaction = transaction
        self.accounts = accounts
        self.sessions = sessions
        self.login_attempts = login_attempts

    async def login(self, login: str, password: str) -> IssuedSession:
        """Проверяет пароль и создаёт независимую сессию."""
        try:
            normalized_login = normalize_login(login)
        except InvalidAccountData as error:
            raise InvalidCredentials() from error

        with password_worker() as worker:
            now = datetime.now(UTC)
            async with self.transaction():
                admitted = await self.login_attempts.claim(
                    hash_token(normalized_login), now, now + LOGIN_WINDOW, LOGIN_LIMIT
                )
                account = (
                    await self.accounts.find_credentials(normalized_login) if admitted else None
                )
            if not admitted:
                raise LoginRateExceeded(int(LOGIN_WINDOW.total_seconds()))
            account_id, stored_hash = account if account is not None else (None, None)
            if not await verify_password(password, stored_hash, worker) or account_id is None:
                raise InvalidCredentials()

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

    async def get_principal(self, token: str) -> Principal | None:
        """Ищет действующую сессию и читает роль из аккаунта."""
        account = await self.sessions.find_session_account(hash_token(token), datetime.now(UTC))
        if account is None:
            return None
        account_id, code, login, expires_at = account
        return Principal(account_id, RoleCode(code), login, expires_at)

    async def current_account(self, token: str) -> CurrentAccount:
        """Возвращает текущий аккаунт и операции, разрешённые его ролью."""
        async with self.transaction():
            principal = await self._require_principal(token)
        return CurrentAccount(
            principal.account_id,
            principal.login,
            principal.expires_at,
            allowed_operations(principal.role),
        )

    async def _require_principal(self, token: str) -> Principal:
        """Требует действующую сессию и возвращает её владельца."""
        principal = await self.get_principal(token)
        if principal is None:
            raise InvalidCredentials()
        return principal

    async def require_operation(self, token: str, operation: str) -> None:
        """Проверяет право аккаунта на операцию в текущей транзакции."""
        principal = await self._require_principal(token)
        if not allows_operation(principal.role, operation):
            raise Forbidden()
