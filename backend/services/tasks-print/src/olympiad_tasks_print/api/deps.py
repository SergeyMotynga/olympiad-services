from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from olympiad_tasks_print.services.access import AccessChecker, AuthorizationService
from olympiad_tasks_print.services.catalog import CatalogService
from olympiad_tasks_print.services.printing import PrintService

bearer = HTTPBearer(auto_error=False)


def require_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None:
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


async def open_session(request: Request) -> AsyncIterator[AsyncSession]:
    engine: AsyncEngine = request.app.state.database
    async with AsyncSession(engine, expire_on_commit=False) as db:
        yield db


def get_authorization(request: Request) -> AuthorizationService:
    checker: AccessChecker | None = request.app.state.access_checker
    return AuthorizationService(checker)


Database = Annotated[AsyncSession, Depends(open_session)]
Authorization = Annotated[AuthorizationService, Depends(get_authorization)]
Token = Annotated[str, Depends(require_token)]


def get_catalog(db: Database, authorization: Authorization) -> CatalogService:
    return CatalogService(db, authorization)


Catalog = Annotated[CatalogService, Depends(get_catalog)]


def get_printing(db: Database, authorization: Authorization) -> PrintService:
    return PrintService(db, authorization)


Printing = Annotated[PrintService, Depends(get_printing)]
