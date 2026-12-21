from __future__ import annotations

from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from olympiad_tasks_print.db.base import Base


class PrintSet(Base):
    """Состав комплекта, выданного одной команде."""

    __tablename__ = "print_sets"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    team_number: Mapped[int] = mapped_column(BigInteger())
    format: Mapped[str] = mapped_column(Text())
    document: Mapped[bytes | None] = mapped_column(deferred=True)
    sheets: Mapped[list[PrintSheet]] = relationship(
        cascade="all, delete-orphan", order_by="PrintSheet.position", lazy="raise"
    )


class PrintSheet(Base):
    """Бланк, выпущенный в комплекте. Хранит исходную строку QR для перепечатки."""

    __tablename__ = "print_sheets"
    __table_args__ = (
        UniqueConstraint("set_id", "position"),
        CheckConstraint(
            "(task_id IS NOT NULL AND task_number IS NOT NULL AND bonus IS NULL) OR "
            "(task_id IS NULL AND task_number IS NULL AND attempt_number IS NULL "
            "AND bonus IS NOT NULL)",
            name="ck_print_sheet_content",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    set_id: Mapped[UUID] = mapped_column(ForeignKey("print_sets.id", ondelete="CASCADE"))
    position: Mapped[int]
    task_id: Mapped[UUID | None] = mapped_column(ForeignKey("tasks.id"))
    task_number: Mapped[int | None]
    attempt_number: Mapped[int | None]
    bonus: Mapped[str | None] = mapped_column(Text())
    qr_data: Mapped[str] = mapped_column(Text())
