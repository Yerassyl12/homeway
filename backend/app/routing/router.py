import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, status
from sqlalchemy import select

from app.core import clock
from app.geo.schemas import Point
from app.identity.deps import CompanyAdmin, DbSession
from app.identity.models import User
from app.identity.router import client_ip
from app.routing import closures_service as svc
from app.routing.closures_models import ClosureSource, RoadClosure
from app.routing.deps import Routing
from app.routing.provider import RoutingUnavailable
from app.routing.schemas import ClosureIn, ClosureOut, LegOut, RouteIn, RouteOut, StatusOut

router = APIRouter(tags=["routing"])


def _active(c: RoadClosure, now: datetime) -> bool:
    return c.starts_at <= now and c.ended_at is None and (c.ends_at is None or c.ends_at > now)


async def _out(db: DbSession, closures: list[RoadClosure]) -> list[ClosureOut]:
    ids = {c.created_by for c in closures}
    names: dict[uuid.UUID, str] = {}
    if ids:
        rows = await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))
        names = {user_id: name for user_id, name in rows}
    now = clock.utcnow()
    return [
        ClosureOut(
            id=c.id,
            center=Point(lat=c.center_lat, lon=c.center_lon),
            radius_m=c.radius_m,
            reason=c.reason,
            source=c.source,
            starts_at=c.starts_at,
            ends_at=c.ends_at,
            ended_at=c.ended_at,
            active=_active(c, now),
            created_by_name=names.get(c.created_by),
        )
        for c in closures
    ]


def _map_date(info: dict[str, Any]) -> str | None:
    value = info.get("tileset_last_modified")
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=clock.utcnow().tzinfo).date().isoformat()
    return None


@router.get("/routing/status")
async def routing_status(db: DbSession, _: CompanyAdmin, routing: Routing) -> StatusOut:
    """Работает ли сервер маршрутов и от какого числа карта."""
    active = await svc.count_active(db)
    try:
        info = await routing.status()
    except RoutingUnavailable:
        return StatusOut(available=False, active_closures=active)
    return StatusOut(
        available=True,
        version=info.get("version"),
        map_date=_map_date(info),
        active_closures=active,
    )


@router.post("/routing/route")
async def check_route(body: RouteIn, _: CompanyAdmin, routing: Routing) -> RouteOut:
    """«Проверить маршрут»: точки по порядку → время, км, отрезки и линия (с учётом перекрытий)."""
    route = await routing.route(body.points)
    return RouteOut(
        duration_s=route.duration_s,
        distance_m=route.distance_m,
        legs=[LegOut(duration_s=leg.duration_s, distance_m=leg.distance_m) for leg in route.legs],
        geometry=route.geometry,
        closures_considered=len(routing.closures),
    )


@router.get("/road-closures")
async def list_closures(
    db: DbSession,
    _: CompanyAdmin,
    state: Literal["active", "past"] = "active",
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[ClosureOut]:
    return await _out(db, await svc.list_closures(db, state=state, limit=limit))


@router.post("/road-closures", status_code=status.HTTP_201_CREATED)
async def create_closure(
    body: ClosureIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> ClosureOut:
    closure = await svc.create_closure(
        db,
        actor=actor,
        center=body.center,
        radius_m=body.radius_m,
        reason=body.reason,
        until=body.until,
        ends_at=body.ends_at,
        source=ClosureSource.COMPANY_ADMIN,
        ip=client_ip(request),
    )
    return (await _out(db, [closure]))[0]


@router.post("/road-closures/{closure_id}/end")
async def end_closure(
    closure_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> ClosureOut:
    closure = await svc.end_closure(db, actor=actor, closure_id=closure_id, ip=client_ip(request))
    return (await _out(db, [closure]))[0]
