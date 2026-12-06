from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column

from olympiad_tasks_print.db.base import Base


class Task(Base):
    """Задача общего каталога."""

    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    statement: Mapped[str] = mapped_column(Text())
    answer: Mapped[str] = mapped_column(Text())
    author_id: Mapped[UUID]
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
