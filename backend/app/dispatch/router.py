import uuid

from fastapi import APIRouter, Request, Response, status

from app.dispatch import drafts, recommend, service
from app.dispatch.schemas import (
    AssignmentIn,
    AssignmentOut,
    CandidateOut,
    ChangeIn,
    DraftOut,
    DraftPublishIn,
    MyShiftOut,
    PlanOut,
    PublishIn,
    RecommendationOut,
    TargetIn,
    UndoIn,
)
from app.identity.deps import CompanyAdmin, DbSession, Driver
from app.identity.router import client_ip
from app.routing.cache import CachedRouting
from app.routing.deps import Routing
from app.shifts.service import parse_shift_date

router = APIRouter(tags=["dispatch"])


@router.get("/drivers/{driver_id}/assignment")
async def get_assignment(driver_id: uuid.UUID, db: DbSession, _: CompanyAdmin) -> AssignmentOut:
    return await service.get_assignment(db, driver_id)


@router.put("/drivers/{driver_id}/assignment")
async def put_assignment(
    driver_id: uuid.UUID, body: AssignmentIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> AssignmentOut:
    return await service.put_assignment(
        db, actor=actor, driver_id=driver_id, data=body, ip=client_ip(request)
    )


@router.delete("/drivers/{driver_id}/assignment")
async def delete_assignment(
    driver_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> AssignmentOut:
    return await service.delete_assignment(
        db, actor=actor, driver_id=driver_id, ip=client_ip(request)
    )


async def _target(
    shift_date: str,
    driver_id: uuid.UUID,
    trips: int | None,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
) -> Response:
    await service.set_target(
        db,
        actor=actor,
        shift_date=parse_shift_date(shift_date),
        driver_id=driver_id,
        trips=trips,
        ip=client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/shifts/{shift_date}/targets/{driver_id}", status_code=204)
async def put_target(
    shift_date: str,
    driver_id: uuid.UUID,
    body: TargetIn,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
) -> Response:
    return await _target(shift_date, driver_id, body.trips, request, db, actor)


@router.delete("/shifts/{shift_date}/targets/{driver_id}", status_code=204)
async def delete_target(
    shift_date: str, driver_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> Response:
    return await _target(shift_date, driver_id, None, request, db, actor)


@router.post("/shifts/{shift_date}/plans/preliminary", status_code=201)
async def build_preliminary(
    shift_date: str, request: Request, db: DbSession, actor: CompanyAdmin, routing: Routing
) -> PlanOut:
    plan = await service.build_preliminary(
        db,
        CachedRouting(routing),
        actor=actor,
        shift_date=parse_shift_date(shift_date),
        ip=client_ip(request),
    )
    return await service.view(db, plan)


@router.post("/shifts/{shift_date}/plans/final", status_code=201)
async def build_final(
    shift_date: str,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
    routing: Routing,
    discard_edits: bool = False,
) -> PlanOut:
    plan = await service.build_final_plan(
        db,
        CachedRouting(routing),
        actor=actor,
        shift_date=parse_shift_date(shift_date),
        ip=client_ip(request),
        discard_edits=discard_edits,
    )
    return await service.view(db, plan)


@router.get("/shifts/{shift_date}/plan")
async def get_plan(shift_date: str, db: DbSession, _: CompanyAdmin) -> PlanOut:
    return await service.current(db, parse_shift_date(shift_date))


@router.post("/plans/{plan_id}/publish")
async def publish(
    plan_id: uuid.UUID, body: PublishIn, request: Request, db: DbSession, actor: CompanyAdmin
) -> PlanOut:
    return await service.publish(
        db, actor=actor, plan_id=plan_id, force=body.force, ip=client_ip(request)
    )


@router.get("/shifts/{shift_date}/recommendations")
async def recommendations(
    shift_date: str, db: DbSession, _: CompanyAdmin, routing: Routing
) -> list[RecommendationOut]:
    """Варианты исправления опубликованного плана; пусто — план соответствует заявкам."""
    return await recommend.list_for(db, CachedRouting(routing), parse_shift_date(shift_date))


@router.post("/recommendations/{recommendation_id}/apply")
async def apply_recommendation(
    recommendation_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> PlanOut:
    return await recommend.apply(
        db, actor=actor, recommendation_id=recommendation_id, ip=client_ip(request)
    )


@router.post("/plan-trips/{trip_id}/nobody-came")
async def nobody_came(
    trip_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin, routing: Routing
) -> list[RecommendationOut]:
    day = await recommend.nobody_came(db, actor=actor, trip_id=trip_id, ip=client_ip(request))
    return await recommend.list_for(db, CachedRouting(routing), day)


@router.post("/shifts/{shift_date}/draft")
async def open_draft(
    shift_date: str, db: DbSession, actor: CompanyAdmin, routing: Routing
) -> DraftOut:
    """Ручная правка: начать или продолжить начатую."""
    return await drafts.open_draft(
        db, CachedRouting(routing), actor=actor, day=parse_shift_date(shift_date)
    )


@router.get("/shifts/{shift_date}/draft")
async def get_draft(shift_date: str, db: DbSession, _: CompanyAdmin, routing: Routing) -> DraftOut:
    return await drafts.get(db, CachedRouting(routing), parse_shift_date(shift_date))


@router.post("/drafts/{draft_id}/changes")
async def change_draft(
    draft_id: uuid.UUID, body: ChangeIn, db: DbSession, actor: CompanyAdmin, routing: Routing
) -> DraftOut:
    return await drafts.change(
        db, CachedRouting(routing), actor=actor, draft_id=draft_id, data=body
    )


@router.post("/drafts/{draft_id}/undo")
async def undo_draft(
    draft_id: uuid.UUID, body: UndoIn, db: DbSession, actor: CompanyAdmin, routing: Routing
) -> DraftOut:
    return await drafts.undo(
        db, CachedRouting(routing), actor=actor, draft_id=draft_id, revision=body.revision
    )


@router.get("/drafts/{draft_id}/trips/{trip_id}/drivers")
async def trip_candidates(
    draft_id: uuid.UUID, trip_id: str, db: DbSession, _: CompanyAdmin, routing: Routing
) -> list[CandidateOut]:
    return await drafts.who_can(db, CachedRouting(routing), draft_id, trip_id)


@router.post("/drafts/{draft_id}/publish")
async def publish_draft(
    draft_id: uuid.UUID,
    body: DraftPublishIn,
    request: Request,
    db: DbSession,
    actor: CompanyAdmin,
    routing: Routing,
) -> PlanOut:
    return await drafts.publish(
        db,
        CachedRouting(routing),
        actor=actor,
        draft_id=draft_id,
        revision=body.revision,
        confirmed=body.confirmed,
        ip=client_ip(request),
    )


@router.delete("/drafts/{draft_id}", status_code=204)
async def discard_draft(
    draft_id: uuid.UUID, request: Request, db: DbSession, actor: CompanyAdmin
) -> Response:
    await drafts.discard(db, actor=actor, draft_id=draft_id, ip=client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/shift/{shift_date}")
async def my_shift(shift_date: str, db: DbSession, driver: Driver) -> MyShiftOut:
    """Водителю: число рейсов (с 18:00) и, после публикации, рейсы с адресами."""
    return await service.my_shift(db, driver=driver, shift_date=parse_shift_date(shift_date))
