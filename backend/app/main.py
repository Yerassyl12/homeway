from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.archive.router import router as archive_router
from app.audit.router import router as audit_router
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import register_error_handlers
from app.directory.drivers_router import router as drivers_router
from app.directory.employees_router import router as employees_router
from app.directory.venues_router import router as venues_router
from app.dispatch.router import router as dispatch_router
from app.dispatch.scheduler import lifespan
from app.geo.router import router as geo_router
from app.identity.router import router as auth_router
from app.identity.users_router import router as users_router
from app.notify.router import router as notify_router
from app.routing.router import router as routing_router
from app.shifts.router import router as shifts_router
from app.trips.router import router as trips_router
from app.updates.router import router as updates_router

API_PREFIX = "/api/v1"

health_router = APIRouter(tags=["health"])


class AppVersionOut(BaseModel):
    android_version_code: int
    android_apk_url: str


@health_router.get("/app/version")
async def app_version() -> AppVersionOut:
    """Есть ли новая версия приложения. Без входа: старое приложение должно узнать о новом."""
    s = get_settings()
    return AppVersionOut(
        android_version_code=s.android_version_code, android_apk_url=s.android_apk_url
    )


@health_router.get("/health")
async def health(
    response: Response, db: Annotated[AsyncSession, Depends(get_db)]
) -> dict[str, str]:
    """Жив ли сервер и есть ли связь с базой данных."""
    try:
        await db.execute(text("SELECT 1"))
    except SQLAlchemyError, OSError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "db": "error"}
    return {"status": "ok", "db": "ok"}


def create_app() -> FastAPI:
    # Описание API — только для разработки: снаружи оно показывает все адреса и поля.
    public_docs = get_settings().environment != "production"
    app = FastAPI(
        title="HomeWay API",
        version="0.1.0",
        lifespan=lifespan,
        openapi_url="/openapi.json" if public_docs else None,
    )
    register_error_handlers(app)
    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(notify_router, prefix=API_PREFIX)
    app.include_router(updates_router, prefix=API_PREFIX)
    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(users_router, prefix=API_PREFIX)
    app.include_router(audit_router, prefix=API_PREFIX)
    app.include_router(geo_router, prefix=API_PREFIX)
    app.include_router(venues_router, prefix=API_PREFIX)
    app.include_router(employees_router, prefix=API_PREFIX)
    app.include_router(drivers_router, prefix=API_PREFIX)
    app.include_router(routing_router, prefix=API_PREFIX)
    app.include_router(shifts_router, prefix=API_PREFIX)
    app.include_router(dispatch_router, prefix=API_PREFIX)
    app.include_router(trips_router, prefix=API_PREFIX)
    app.include_router(archive_router, prefix=API_PREFIX)
    return app


app = create_app()
