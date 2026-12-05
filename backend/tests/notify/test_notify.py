"""Уведомления: адрес телефона, новый план, изменения, напоминания — каждое один раз."""

from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.directory.models import VenueAdmin
from app.identity.models import Role
from app.notify import events, service
from app.notify.fcm import Message
from tests.conftest import FakeClock, LoginAs, SentPush
from tests.dispatch.conftest import API, almaty
from tests.trips.test_trips_api import give_first_trip_away

pytestmark = pytest.mark.usefixtures("fake_roads")
TOKEN = "fcm-token-" + "x" * 20


async def register(client: AsyncClient, h: dict[str, str], token: str = TOKEN) -> None:
    r = await client.put(
        f"{API}/me/push-token", headers=h, json={"token": token, "platform": "android"}
    )
    assert r.status_code == 204, r.text


def texts(sent: SentPush, token: str) -> list[str]:
    return [f"{m.title} | {m.body}" for m in sent.messages if m.token == token]


async def test_token_saved_moved_and_removed(
    client: AsyncClient, login_as: LoginAs, sent_push: SentPush, db: AsyncSession
) -> None:
    u1, h1 = await login_as(Role.DRIVER)
    u2, h2 = await login_as(Role.DRIVER)
    await register(client, h1)
    await register(client, h2)  # тот же телефон, вошёл другой — уведомления ему
    assert await service.push(db, [u1.id], "a", "b", "plan") == 0
    assert await service.push(db, [u2.id], "a", "b", "plan") == 1
    await service.wait_all()
    assert sent_push.messages == [Message(TOKEN, "a", "b", {"screen": "plan"})]
    r = await client.post(
        f"{API}/me/push-token/remove", headers=h2, json={"token": TOKEN, "platform": "android"}
    )
    assert r.status_code == 204
    assert await service.push(db, [u2.id], "a", "b", "plan") == 0
    bad = await client.put(
        f"{API}/me/push-token", headers=h1, json={"token": "x", "platform": "android"}
    )
    assert bad.status_code == 422
    assert (
        await client.put(f"{API}/me/push-token", json={"token": TOKEN, "platform": "android"})
    ).status_code == 401


async def test_dead_token_is_forgotten_and_no_sender_is_quiet(
    client: AsyncClient, login_as: LoginAs, sent_push: SentPush, db: AsyncSession
) -> None:
    u, h = await login_as(Role.DRIVER)
    await register(client, h)
    sent_push.dead.add(TOKEN)
    assert await service.push(db, [u.id], "a", "b", "plan") == 1
    await service.wait_all()
    service.set_sender(None)
    from app.core.config import get_settings

    get_settings().firebase_key_file, old = "/nonexistent.json", get_settings().firebase_key_file
    try:
        assert await service.push(db, [u.id], "a", "b", "plan") == 0
    finally:
        get_settings().firebase_key_file = old
        service.set_sender(sent_push)


async def test_plan_published_and_changed(
    world: Any,
    client: AsyncClient,
    sent_push: SentPush,
    clock: FakeClock,
    db: AsyncSession,
    login_as: LoginAs,
) -> None:
    a, p, other, venue, _ = world
    await register(client, p.h, "tok-first-" + "1" * 20)
    await register(client, other.h, "tok-other-" + "2" * 20)
    venue_admin, vh = await login_as(Role.VENUE_ADMIN)
    db.add(VenueAdmin(venue_id=venue.id, user_id=venue_admin.id))
    await db.flush()
    await register(client, vh, "tok-venue-" + "3" * 20)
    await give_first_trip_away(a)
    await service.wait_all()
    assert texts(sent_push, "tok-first-" + "1" * 20)[0].startswith("План изменился | ")
    assert any("План изменился" in t for t in texts(sent_push, "tok-other-" + "2" * 20))
    assert texts(sent_push, "tok-venue-" + "3" * 20) == [
        "Машины на сегодня изменились | Откройте «Смена» и отправьте сотрудникам ссылки"
        " — там видно машину и время."
    ]


async def test_reminders_once(
    world: Any, client: AsyncClient, sent_push: SentPush, clock: FakeClock, db: AsyncSession
) -> None:
    _, p, *_ = world
    await register(client, p.h)
    t = await p.trip()
    clock.now = almaty(28, 21, 30) + timedelta(minutes=1)  # первый рейс на точке в 21:55
    assert await events.reminders(db) == 1
    assert await events.reminders(db) == 0  # не дважды
    await service.wait_all()
    assert texts(sent_push, TOKEN) == [
        f"Скоро выезжать | Рейс {t['label']}: на точке в 21:55. Нажмите «Еду на точку»."
    ]


async def test_venue_reminders_before_deadlines(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: Any,
    sent_push: SentPush,
    clock: FakeClock,
    db: AsyncSession,
) -> None:
    admin, h = await login_as(Role.VENUE_ADMIN)
    await venue_factory(admins=[admin])
    await register(client, h)
    clock.now = almaty(28, 17, 0)  # рано
    assert await events.reminders(db) == 0
    clock.now = almaty(28, 17, 40)
    assert await events.reminders(db) == 1
    assert await events.reminders(db) == 0
    await service.wait_all()
    assert texts(sent_push, TOKEN) == [
        "Нужна ли развозка сегодня? | Ответьте до 18:00 в приложении."
    ]


async def test_first_plan_tells_driver_how_many_trips(
    world: Any, client: AsyncClient, sent_push: SentPush, db: AsyncSession
) -> None:
    from sqlalchemy import select

    from app.dispatch.models import Plan

    _, p, *_ = world
    await register(client, p.h)
    first = await db.scalar(
        select(Plan).where(Plan.kind == "final", Plan.status == "published").order_by(Plan.version)
    )
    assert first is not None
    await events.plan_published(db, first)
    await service.wait_all()
    (msg,) = texts(sent_push, TOKEN)
    assert msg.startswith("У вас рейсов на ночь: ") and "21:55, Алма" in msg
