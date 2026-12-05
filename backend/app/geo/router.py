from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Query

from app.geo.schemas import ParsedLocation, ParseIn
from app.geo.search import AddressHit, search
from app.geo.service import HTTP_TIMEOUT_S, parse_location
from app.identity.deps import DbSession, require_role
from app.identity.models import Role, User

router = APIRouter(prefix="/geo", tags=["geo"])
# Адрес вводят все, у кого есть адреса: админы (сотрудники, заведения) и водитель (свой дом).
AddressEditor = Annotated[
    User, Depends(require_role(Role.COMPANY_ADMIN, Role.VENUE_ADMIN, Role.DRIVER))
]


async def get_http_client() -> AsyncIterator[httpx.AsyncClient]:
    """HTTP-клиент для раскрытия коротких ссылок; в тестах подменяется."""
    async with httpx.AsyncClient(
        timeout=HTTP_TIMEOUT_S, headers={"User-Agent": "HomeWay/1.0"}
    ) as client:
        yield client


HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]


@router.post("/parse")
async def parse(body: ParseIn, _: AddressEditor, http: HttpClient) -> ParsedLocation:
    """Ссылка 2GIS или координаты → точка. Ничего не сохраняет."""
    return await parse_location(body.text, http)


@router.get("/search")
async def search_address(
    db: DbSession, _: AddressEditor, q: Annotated[str, Query(min_length=2, max_length=200)]
) -> list[AddressHit]:
    """«Панфилова 26» → до 5 вариантов. Нет такого дома — улицы (точку уточнить на карте)."""
    return await search(db, q)
