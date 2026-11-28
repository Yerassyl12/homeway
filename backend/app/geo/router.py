from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends

from app.geo.schemas import ParsedLocation, ParseIn
from app.geo.service import HTTP_TIMEOUT_S, parse_location
from app.identity.deps import require_role
from app.identity.models import Role, User

router = APIRouter(prefix="/geo", tags=["geo"])

AdminOfAnyKind = Annotated[User, Depends(require_role(Role.COMPANY_ADMIN, Role.VENUE_ADMIN))]


async def get_http_client() -> AsyncIterator[httpx.AsyncClient]:
    """HTTP-клиент для раскрытия коротких ссылок; в тестах подменяется."""
    async with httpx.AsyncClient(
        timeout=HTTP_TIMEOUT_S, headers={"User-Agent": "HomeWay/1.0"}
    ) as client:
        yield client


HttpClient = Annotated[httpx.AsyncClient, Depends(get_http_client)]


@router.post("/parse")
async def parse(body: ParseIn, _: AdminOfAnyKind, http: HttpClient) -> ParsedLocation:
    """Ссылка 2GIS или координаты → точка. Ничего не сохраняет."""
    return await parse_location(body.text, http)
