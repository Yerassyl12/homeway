"""Откуда другие модули берут провайдер маршрутов.

get_routing() — зависимость FastAPI: провайдер уже знает о всех действующих перекрытиях.
routing_for() — то же для фоновых задач (dispatch), где нет запроса.
"""

from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.identity.deps import DbSession
from app.routing.closures_service import active_rings
from app.routing.valhalla import ValhallaProvider


async def get_http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=get_settings().routing_timeout_s) as client:
        yield client


async def routing_for(db: AsyncSession, http: httpx.AsyncClient) -> ValhallaProvider:
    settings = get_settings()
    return ValhallaProvider(
        http,
        base_url=settings.routing_url,
        duration_factor=settings.routing_duration_factor,
        closures=await active_rings(db),
    )


async def get_routing(
    db: DbSession, http: Annotated[httpx.AsyncClient, Depends(get_http)]
) -> ValhallaProvider:
    return await routing_for(db, http)


Routing = Annotated[ValhallaProvider, Depends(get_routing)]
