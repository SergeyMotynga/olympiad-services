"""Собирает сценарии с адаптерами PostgreSQL, Redis и рендером PDF."""

from sqlalchemy.ext.asyncio import AsyncSession

from olympiad_tasks_print.repositories.printing import PrintRepository
from olympiad_tasks_print.repositories.tasks import TaskRepository
from olympiad_tasks_print.services.access import AuthorizationService
from olympiad_tasks_print.services.catalog import CatalogService
from olympiad_tasks_print.services.pdf import render_print_set
from olympiad_tasks_print.services.printing import PrintService
from olympiad_tasks_print.services.renders import RenderQueue
from olympiad_tasks_print.services.storage import PdfCache


def build_catalog(db: AsyncSession, authorization: AuthorizationService) -> CatalogService:
    return CatalogService(db.begin, TaskRepository(db), authorization)


def build_printing(
    db: AsyncSession,
    authorization: AuthorizationService,
    cache: PdfCache | None,
    renders: RenderQueue,
) -> PrintService:
    return PrintService(
        db.begin,
        TaskRepository(db),
        PrintRepository(db),
        authorization,
        render_print_set,
        cache,
        renders,
    )
