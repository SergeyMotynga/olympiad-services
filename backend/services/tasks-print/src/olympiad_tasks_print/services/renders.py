from asyncio import CancelledError, Semaphore, Task, create_task, shield
from collections.abc import Callable, Coroutine
from typing import Any
from uuid import UUID

from olympiad_tasks_print.dto.printing import PrintSelection
from olympiad_tasks_print.exceptions.tasks import PrintSetConflict

Work = Callable[[], Coroutine[Any, Any, bytes]]


class RenderQueueFull(Exception):
    pass


class RenderQueue:
    def __init__(self) -> None:
        self.slots = Semaphore(2)
        self.jobs: dict[tuple[str, UUID], tuple[PrintSelection | None, Task[bytes]]] = {}

    async def run(
        self, key: tuple[str, UUID], work: Work, selection: PrintSelection | None = None
    ) -> bytes:
        pending = self.jobs.get(key)
        if pending is not None:
            current, job = pending
            if current != selection:
                raise PrintSetConflict()
            return await shield(job)
        if len(self.jobs) >= 8:
            raise RenderQueueFull()

        async def execute() -> bytes:
            try:
                async with self.slots:
                    return await work()
            finally:
                del self.jobs[key]

        job = create_task(execute())
        self.jobs[key] = (selection, job)
        try:
            return await shield(job)
        except CancelledError:
            while not job.done():
                try:
                    await shield(job)
                except CancelledError:
                    continue
                except Exception:
                    break
            if not job.cancelled():
                job.exception()
            raise
