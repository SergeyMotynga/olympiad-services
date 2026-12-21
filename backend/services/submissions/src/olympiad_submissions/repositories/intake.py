from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from olympiad_submissions.services.errors import Conflict


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Period(Base):
    __tablename__ = "periods"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    opened_at: Mapped[datetime]
    deadline: Mapped[datetime]
    author_id: Mapped[UUID]


@dataclass(frozen=True)
class Filters:
    team_number: int | None = None
    task_number: int | None = None
    author_id: UUID | None = None
    status: Literal["accepted", "rejected"] | None = None
    offset: int = 0


class IntakeRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def open(self, period: Period) -> None:
        self.db.add(period)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23P01":
                raise
            raise Conflict("Приём уже открыт.") from exc

    async def get(self, id: UUID) -> Submission | None:
        return await self.db.get(Submission, id)

    async def reload(self, id: UUID) -> Submission:
        return await self.db.get_one(Submission, id, populate_existing=True)

    async def current(self, at: datetime) -> Period | None:
        return (
            await self.db.scalars(
                select(Period)
                .where(Period.opened_at <= at)
                .order_by(Period.opened_at.desc())
                .limit(1)
            )
        ).first()

    async def lock_period(self, id: UUID) -> Period:
        return (
            await self.db.scalars(select(Period).where(Period.id == id).with_for_update())
        ).one()

    async def insert_or_get(self, entry: Submission) -> Submission:
        """Ключ общий для всех периодов. После конфликта читаем победившую запись."""
        query = (
            insert(Submission)
            .values(
                id=entry.id,
                period_id=entry.period_id,
                author_id=entry.author_id,
                received_at=entry.received_at,
                fingerprint=entry.fingerprint,
                team_number=entry.team_number,
                sheet_id=entry.sheet_id,
                manual=entry.manual,
                qr=entry.qr,
                photo=entry.photo,
                media_type=entry.media_type,
                task_id=entry.task_id,
                task_number=entry.task_number,
                attempt_number=entry.attempt_number,
                bonus=entry.bonus,
                reason=entry.reason,
            )
            .on_conflict_do_nothing(index_elements=[Submission.id])
            .returning(Submission)
        )
        saved = await self.db.scalar(query)
        return saved if saved is not None else await self.reload(entry.id)

    async def closed_by_bonus(self, row: Submission) -> bool:
        query = select(Submission.id).where(
            Submission.period_id == row.period_id,
            Submission.team_number == row.team_number,
            Submission.task_id == row.task_id,
            Submission.bonus.is_not(None),
            Submission.reason.is_(None),
            Submission.id != row.id,
        )
        return await self.db.scalar(query.limit(1)) is not None

    async def accepted(self, period_id: UUID, sheet_id: UUID, exclude: UUID | None = None) -> bool:
        query = select(Submission.id).where(
            Submission.period_id == period_id,
            Submission.sheet_id == sheet_id,
            Submission.reason.is_(None),
            Submission.id != exclude,
        )
        return await self.db.scalar(query) is not None

    async def stats(self, period: UUID) -> list[tuple[UUID, int]]:
        from sqlalchemy import func

        query = (
            select(Submission.task_id, func.count())
            .where(Submission.period_id == period, Submission.reason.is_(None))
            .group_by(Submission.task_id)
            .order_by(Submission.task_id)
        )
        return [(task, count) for task, count in await self.db.execute(query) if task is not None]

    async def history(self, filters: Filters) -> Sequence[Submission]:
        query = (
            select(Submission)
            .order_by(Submission.received_at.desc(), Submission.id.desc())
            .limit(50)
        )
        if filters.team_number is not None:
            query = query.where(Submission.team_number == filters.team_number)
        if filters.task_number is not None:
            query = query.where(Submission.task_number == filters.task_number)
        if filters.author_id is not None:
            query = query.where(Submission.author_id == filters.author_id)
        if filters.status:
            query = query.where(
                Submission.reason.is_(None)
                if filters.status == "accepted"
                else Submission.reason.is_not(None)
            )
        return (await self.db.scalars(query.offset(filters.offset))).all()

    async def photo(self, id: UUID) -> tuple[bytes, str] | None:
        row = (
            await self.db.execute(
                select(Submission.photo, Submission.media_type).where(Submission.id == id)
            )
        ).one_or_none()
        return (row[0], row[1]) if row else None


class Submission(Base):
    __tablename__ = "submissions"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    period_id: Mapped[UUID] = mapped_column(ForeignKey("periods.id"))
    author_id: Mapped[UUID]
    received_at: Mapped[datetime]
    fingerprint: Mapped[bytes]
    team_number: Mapped[int] = mapped_column(BigInteger)
    sheet_id: Mapped[UUID]
    manual: Mapped[bool]
    qr: Mapped[str]
    photo: Mapped[bytes] = mapped_column(deferred=True)
    media_type: Mapped[str]
    task_id: Mapped[UUID | None]
    task_number: Mapped[int | None]
    attempt_number: Mapped[int | None]
    bonus: Mapped[str | None]
    reason: Mapped[str | None]
    revision: Mapped[int] = mapped_column(default=1)
    edited_by: Mapped[UUID | None]
    edited_at: Mapped[datetime | None]

    @property
    def status(self) -> str:
        return "rejected" if self.reason else "accepted"
