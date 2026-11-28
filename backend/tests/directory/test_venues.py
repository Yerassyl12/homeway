import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.identity.models import Role
from tests.conftest import LoginAs, UserFactory, bearer, login
from tests.directory.factories import EmployeeFactory, VenueFactory

API = "/api/v1/venues"
NEW_VENUE = {
    "name": "  Ресторан Алма ",
    "kind": "restaurant",
    "address_text": "пр. Достык 5",
    "pickup": {"lat": 43.2389, "lon": 76.9455},
    "pickup_note": "служебный вход со двора",
}


async def events(db: AsyncSession, action: str) -> list[AuditEvent]:
    return list(await db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


async def test_company_admin_creates_venue_and_assigns_two_admins(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, db: AsyncSession
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    first = await user_factory(Role.VENUE_ADMIN, full_name="Айгерим")
    second = await user_factory(Role.VENUE_ADMIN, full_name="Бауыржан")

    created = await client.post(API, headers=headers, json=NEW_VENUE)
    assert created.status_code == 201, created.text
    venue = created.json()
    assert venue["name"] == "Ресторан Алма"
    assert venue["pickup"] == {"lat": 43.2389, "lon": 76.9455}
    assert venue["admins"] == [] and venue["employees_count"] == 0

    r = await client.put(
        f"{API}/{venue['id']}/admins",
        headers=headers,
        json={"user_ids": [str(first.id), str(second.id)]},
    )
    assert r.status_code == 200
    assert [a["full_name"] for a in r.json()["admins"]] == ["Айгерим", "Бауыржан"]

    for admin in (first, second):
        h = bearer(await login(client, admin.phone))
        mine = await client.get("/api/v1/me/venues", headers=h)
        assert mine.json() == [{"id": venue["id"], "name": "Ресторан Алма"}]
        listed = await client.get(API, headers=h)
        assert [v["id"] for v in listed.json()["items"]] == [venue["id"]]

    (created_event,) = await events(db, "venue.created")
    assert created_event.payload["pickup"] == {"lat": 43.239, "lon": 76.945}
    (admins_event,) = await events(db, "venue.admins_changed")
    assert sorted(admins_event.payload["added"]) == sorted([str(first.id), str(second.id)])


async def test_admins_are_replaced_and_must_be_venue_admins(
    client: AsyncClient,
    login_as: LoginAs,
    user_factory: UserFactory,
    venue_factory: VenueFactory,
    db: AsyncSession,
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    old = await user_factory(Role.VENUE_ADMIN)
    new = await user_factory(Role.VENUE_ADMIN)
    driver = await user_factory(Role.DRIVER)
    venue = await venue_factory(admins=[old])

    wrong = await client.put(
        f"{API}/{venue.id}/admins", headers=headers, json={"user_ids": [str(driver.id)]}
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "not_a_venue_admin"

    r = await client.put(
        f"{API}/{venue.id}/admins", headers=headers, json={"user_ids": [str(new.id)]}
    )
    assert [a["id"] for a in r.json()["admins"]] == [str(new.id)]
    (event,) = await events(db, "venue.admins_changed")
    assert event.payload == {"added": [str(new.id)], "removed": [str(old.id)]}

    same = await client.put(
        f"{API}/{venue.id}/admins", headers=headers, json={"user_ids": [str(new.id)]}
    )
    assert same.status_code == 200
    assert len(await events(db, "venue.admins_changed")) == 1


async def test_update_records_only_changes(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory, db: AsyncSession
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    venue = await venue_factory(name="Старое", pickup_note="во дворе")

    r = await client.patch(
        f"{API}/{venue.id}",
        headers=headers,
        json={
            "name": "Новое",
            "kind": "restaurant",
            "pickup": {"lat": 43.25, "lon": 76.95},
            "pickup_note": None,
        },
    )

    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Новое" and body["pickup_note"] is None
    (event,) = await events(db, "venue.updated")
    assert event.payload["changes"]["name"] == ["Старое", "Новое"]
    assert event.payload["changes"]["pickup"][1] == {"lat": 43.25, "lon": 76.95}
    assert "kind" not in event.payload["changes"]

    noop = await client.patch(f"{API}/{venue.id}", headers=headers, json={"name": "Новое"})
    assert noop.status_code == 200
    assert len(await events(db, "venue.updated")) == 1


async def test_validation(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    venue = await venue_factory()

    astana = await client.post(
        API, headers=headers, json={**NEW_VENUE, "pickup": {"lat": 51.1, "lon": 71.4}}
    )
    assert astana.json()["error"]["code"] == "point_outside_service_area"
    moved = await client.patch(
        f"{API}/{venue.id}", headers=headers, json={"pickup": {"lat": 76.9, "lon": 43.2}}
    )
    assert moved.status_code == 422
    blank = await client.post(API, headers=headers, json={**NEW_VENUE, "name": "   "})
    assert blank.status_code == 422
    extra = await client.post(API, headers=headers, json={**NEW_VENUE, "is_active": False})
    assert extra.status_code == 422
    missing = await client.get(f"{API}/00000000-0000-0000-0000-000000000000", headers=headers)
    assert missing.status_code == 404


async def test_deactivate_and_activate(
    client: AsyncClient,
    login_as: LoginAs,
    user_factory: UserFactory,
    venue_factory: VenueFactory,
    db: AsyncSession,
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    admin = await user_factory(Role.VENUE_ADMIN)
    venue = await venue_factory(admins=[admin])

    off = await client.post(f"{API}/{venue.id}/deactivate", headers=headers)
    assert off.json()["is_active"] is False
    again = await client.post(f"{API}/{venue.id}/deactivate", headers=headers)
    assert again.status_code == 200
    h = bearer(await login(client, admin.phone))
    assert (await client.get("/api/v1/me/venues", headers=h)).json() == []
    inactive = await client.get(API, headers=headers, params={"active": "false"})
    assert [v["id"] for v in inactive.json()["items"]] == [str(venue.id)]

    on = await client.post(f"{API}/{venue.id}/activate", headers=headers)
    assert on.json()["is_active"] is True
    assert len(await events(db, "venue.deactivated")) == 1
    assert len(await events(db, "venue.activated")) == 1


async def test_list_search_counts_and_pagination(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    employee_factory: EmployeeFactory,
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    mega = await venue_factory(name="Мега Парк", address_text="ул. Макатаева 127")
    await venue_factory(name="Дастархан 100%")
    await employee_factory(mega)
    await employee_factory(mega)
    await employee_factory(mega, is_active=False)

    found = await client.get(API, headers=headers, params={"q": "макатаева"})
    assert [v["name"] for v in found.json()["items"]] == ["Мега Парк"]
    assert found.json()["items"][0]["employees_count"] == 2
    percent = await client.get(API, headers=headers, params={"q": "100%"})
    assert percent.json()["total"] == 1
    page = await client.get(API, headers=headers, params={"limit": 1})
    assert len(page.json()["items"]) == 1 and page.json()["total"] >= 2


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "", NEW_VENUE),
        ("patch", "/{id}", {"name": "X"}),
        ("post", "/{id}/deactivate", None),
        ("post", "/{id}/activate", None),
        ("put", "/{id}/admins", {"user_ids": []}),
    ],
)
async def test_only_company_admin_changes_venues(
    client: AsyncClient,
    login_as: LoginAs,
    venue_factory: VenueFactory,
    method: str,
    path: str,
    body: dict[str, object] | None,
) -> None:
    venue_admin, admin_headers = await login_as(Role.VENUE_ADMIN)
    _, driver_headers = await login_as(Role.DRIVER)
    venue = await venue_factory(admins=[venue_admin])
    url = API + path.format(id=venue.id)

    for headers in (admin_headers, driver_headers):
        r = await client.request(method, url, headers=headers, json=body)
        assert r.status_code == 403
    anon = await client.request(method, url, json=body)
    assert anon.status_code == 401


async def test_venue_admin_reads_only_own_venues_and_driver_nothing(
    client: AsyncClient, login_as: LoginAs, venue_factory: VenueFactory
) -> None:
    venue_admin, headers = await login_as(Role.VENUE_ADMIN)
    _, driver = await login_as(Role.DRIVER)
    mine = await venue_factory(admins=[venue_admin])
    foreign = await venue_factory()

    assert (await client.get(f"{API}/{mine.id}", headers=headers)).status_code == 200
    assert (await client.get(f"{API}/{foreign.id}", headers=headers)).status_code == 404
    assert (await client.get(API, headers=driver)).status_code == 403
    assert (await client.get("/api/v1/me/venues", headers=driver)).status_code == 403
