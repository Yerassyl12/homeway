import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.core.errors import DomainError
from app.geo.schemas import Point
from app.identity.models import Role
from app.routing import closures_service as svc
from app.routing.closures_models import ClosureSource
from app.routing.deps import routing_for
from app.routing.fake import haversine_m
from tests.conftest import FakeClock, UserFactory

CENTER = Point(lat=43.2389, lon=76.9455)


async def make(db: AsyncSession, actor: object, **kwargs: object):  # type: ignore[no-untyped-def]
    params: dict[str, object] = {
        "center": CENTER,
        "radius_m": 50,
        "reason": "ремонт",
        "until": "forever",
        "ends_at": None,
        "source": ClosureSource.COMPANY_ADMIN,
        "ip": "127.0.0.1",
    }
    params.update(kwargs)
    return await svc.create_closure(db, actor=actor, **params)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("utc_now", "expected_utc"),
    [
        # 01:30 по Алматы (UTC+5) → сегодня 08:00 по Алматы = 03:00 UTC.
        (datetime(2026, 11, 28, 20, 30, tzinfo=UTC), datetime(2026, 11, 29, 3, 0, tzinfo=UTC)),
        # 21:00 по Алматы → завтра 08:00.
        (datetime(2026, 11, 28, 16, 0, tzinfo=UTC), datetime(2026, 11, 29, 3, 0, tzinfo=UTC)),
        # ровно 08:00 → следующее утро.
        (datetime(2026, 11, 29, 3, 0, tzinfo=UTC), datetime(2026, 11, 30, 3, 0, tzinfo=UTC)),
    ],
)
def test_next_morning_is_8am_almaty(utc_now: datetime, expected_utc: datetime) -> None:
    assert svc.next_morning(utc_now) == expected_utc


async def test_until_morning_stops_by_itself(
    db: AsyncSession, user_factory: UserFactory, clock: FakeClock
) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)
    clock.now = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)  # 01:00 в Алматы

    closure = await make(db, admin, until="morning")

    assert closure.ends_at == datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
    assert len(await svc.active_rings(db)) == 1
    assert await svc.count_active(db) == 1
    clock.now = datetime(2026, 11, 29, 2, 59, tzinfo=UTC)
    assert len(await svc.active_rings(db)) == 1
    clock.now = datetime(2026, 11, 29, 3, 0, tzinfo=UTC)
    assert await svc.active_rings(db) == []
    assert [c.id for c in await svc.list_closures(db, state="past", limit=10)] == [closure.id]


async def test_ring_is_a_circle_of_the_right_size(
    db: AsyncSession, user_factory: UserFactory
) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)
    await make(db, admin, radius_m=100)

    (ring,) = await svc.active_rings(db)

    assert len(ring) == 17 and ring[0] == ring[-1]
    for lon, lat in ring:
        assert 99 < haversine_m(CENTER, Point(lat=lat, lon=lon)) < 101


async def test_end_early_and_audit(db: AsyncSession, user_factory: UserFactory) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)
    closure = await make(db, admin, until="date", ends_at=datetime.now(UTC) + timedelta(days=3))

    ended = await svc.end_closure(db, actor=admin, closure_id=closure.id, ip="1.1.1.1")
    again = await svc.end_closure(db, actor=admin, closure_id=closure.id, ip="1.1.1.1")

    assert ended.ended_by == admin.id and again.ended_at == ended.ended_at
    assert await svc.active_rings(db) == []
    actions = list(
        await db.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == str(closure.id)))
    )
    assert sorted(actions) == ["road_closure.created", "road_closure.ended"]
    created = await db.scalar(select(AuditEvent).where(AuditEvent.action == "road_closure.created"))
    assert created is not None and created.payload["center"] == {"lat": 43.239, "lon": 76.945}


async def test_validation(db: AsyncSession, user_factory: UserFactory) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)

    with pytest.raises(DomainError) as past:
        await make(db, admin, until="date", ends_at=datetime.now(UTC) - timedelta(hours=1))
    assert past.value.code == "invalid_ends_at"
    with pytest.raises(DomainError) as no_date:
        await make(db, admin, until="date")
    assert no_date.value.code == "invalid_ends_at"
    with pytest.raises(DomainError) as far:
        await make(db, admin, center=Point(lat=51.1, lon=71.4))
    assert far.value.code == "point_outside_service_area"
    with pytest.raises(DomainError) as missing:
        await svc.end_closure(db, actor=admin, closure_id=uuid.uuid4(), ip="x")
    assert missing.value.status_code == 404


async def test_routing_gets_exactly_the_active_closures(
    db: AsyncSession, user_factory: UserFactory
) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)
    keep = await make(db, admin)
    gone = await make(db, admin, center=Point(lat=43.25, lon=76.92))
    await svc.end_closure(db, actor=admin, closure_id=gone.id, ip="x")

    async with httpx.AsyncClient() as http:
        provider = await routing_for(db, http)

    assert len(provider.closures) == 1
    lon, lat = provider.closures[0][0]
    assert abs(lat - keep.center_lat) < 0.001 and abs(lon - keep.center_lon) < 0.001


def test_cli_route(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import contextlib
    import types

    from app import cli
    from app.routing import deps
    from app.routing.fake import FakeProvider

    async def fake_routing_for(db: object, http: object) -> FakeProvider:
        return FakeProvider(closures=[[(76.9, 43.2)]])

    async def no_dispose() -> None:
        return None

    monkeypatch.setattr(deps, "routing_for", fake_routing_for)
    monkeypatch.setattr(cli, "SessionLocal", lambda: contextlib.nullcontext())
    monkeypatch.setattr(cli, "engine", types.SimpleNamespace(dispose=no_dispose))

    assert cli.main(["route", "43.26,76.92", "43.26, 76.93", "43.27,76.93"]) == 0
    out = capsys.readouterr().out
    assert "учтено перекрытий: 1" in out and "отрезок 2" in out
