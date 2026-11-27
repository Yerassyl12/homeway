from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import register_error_handlers

API_PREFIX = "/api/v1"

health_router = APIRouter(tags=["health"])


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
    app = FastAPI(title="HomeWay API", version="0.1.0")
    register_error_handlers(app)
    app.include_router(health_router, prefix=API_PREFIX)
    return app


app = create_app()
