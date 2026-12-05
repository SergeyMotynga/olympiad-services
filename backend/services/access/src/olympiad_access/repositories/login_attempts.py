"""Хранит общее для реплик окно попыток входа."""

from datetime import datetime

from sqlalchemy import case, delete, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_access.models.accounts import LoginAttempt


class LoginAttemptRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def claim(self, key: bytes, now: datetime, expires_at: datetime, limit: int) -> bool:
        window = LoginAttempt
        expired = window.expires_at <= now
        query = insert(window).values(login_key=key, expires_at=expires_at, attempts=1)
        admitted = query.on_conflict_do_update(
            index_elements=[window.login_key],
            set_={
                "expires_at": case((expired, expires_at), else_=window.expires_at),
                "attempts": case((expired, 1), else_=window.attempts + 1),
            },
            where=or_(expired, window.attempts < limit),
        ).returning(window.attempts)
        return (await self.db.execute(admitted)).scalar_one_or_none() is not None

    async def prune(self, now: datetime) -> None:
        await self.db.execute(delete(LoginAttempt).where(LoginAttempt.expires_at <= now))
