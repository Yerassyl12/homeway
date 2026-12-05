import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.core.storage import LocalStorage, get_storage
from app.directory.drivers_service import display_plate, normalize_plate
from app.identity.models import Role
from tests.conftest import LoginAs, UserFactory, bearer, login
from tests.directory.factories import VenueFactory

HOME = {"point": {"lat": 43.21, "lon": 76.85}, "source": "coordinates"}
CAR = {"plate": "123 abc 02", "make_model": "Toyota Alphard", "color": "белый", "seats": 6}


@pytest.fixture
def storage(app: FastAPI, tmp_path: Path) -> Iterator[LocalStorage]:
    local = LocalStorage(tmp_path / "uploads")
    app.dependency_overrides[get_storage] = lambda: local
    yield local


def jpeg(size: tuple[int, int] = (2000, 1500)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format="JPEG")
    return out.getvalue()


async def events(db: AsyncSession, action: str) -> list[AuditEvent]:
    return list(await db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


@pytest.mark.parametrize(
    ("raw", "plate", "shown"),
    [
        ("123 abc 02", "123ABC02", "123 ABC 02"),
        ("123-АВС-02", "123ABC02", "123 ABC 02"),  # кириллица
        ("A123BC", "A123BC", "A123BC"),
    ],
)
def test_plate_normalization(raw: str, plate: str, shown: str) -> None:
    assert normalize_plate(raw) == plate
    assert display_plate(plate) == shown


async def test_admin_fills_driver_and_driver_sees_it(
    client: AsyncClient,
    login_as: LoginAs,
    user_factory: UserFactory,
    venue_factory: VenueFactory,
    storage: LocalStorage,
    db: AsyncSession,
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER, full_name="Ержан")
    venue = await venue_factory(name="Мега")
    base = f"/api/v1/drivers/{driver.id}"

    empty = await client.get(f"{base}/profile", headers=admin)
    assert empty.json()["complete"] is False and empty.json()["vehicle"] is None

    profile = await client.put(
        f"{base}/profile",
        headers=admin,
        json={"home": HOME, "home_note": "ЖК Алатау", "preferred_venue_ids": [str(venue.id)]},
    )
    assert profile.status_code == 200, profile.text
    assert profile.json()["preferred_venues"] == [{"id": str(venue.id), "name": "Мега"}]
    assert profile.json()["complete"] is False  # ещё нет машины

    car = await client.put(f"{base}/vehicle", headers=admin, json=CAR)
    assert car.status_code == 200, car.text
    vehicle = car.json()["vehicle"]
    assert vehicle["plate"] == "123ABC02" and vehicle["plate_display"] == "123 ABC 02"
    assert vehicle["seats"] == 6 and vehicle["has_photo"] is False
    assert car.json()["complete"] is True

    photo = await client.put(
        f"{base}/vehicle/photo", headers=admin, files={"photo": ("car.jpg", jpeg(), "image/jpeg")}
    )
    assert photo.status_code == 200, photo.text
    assert photo.json()["vehicle"]["has_photo"] is True

    me = bearer(await login(client, driver.phone))
    mine = await client.get("/api/v1/me/driver-profile", headers=me)
    assert mine.json()["vehicle"]["plate_display"] == "123 ABC 02"
    assert mine.json()["home"] == HOME["point"]
    image = await client.get(f"/api/v1/vehicles/{vehicle['id']}/photo", headers=me)
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert max(Image.open(io.BytesIO(image.content)).size) == 1280

    for action in ("driver_profile.updated", "vehicle.updated", "vehicle.photo_updated"):
        assert len(await events(db, action)) == 1, action


async def test_new_photo_replaces_old_file(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, storage: LocalStorage
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    base = f"/api/v1/drivers/{driver.id}"
    await client.put(f"{base}/vehicle", headers=admin, json=CAR)

    no_file = await client.put(f"{base}/vehicle/photo", headers=admin)
    assert no_file.status_code == 422
    for _ in range(2):
        await client.put(
            f"{base}/vehicle/photo", headers=admin, files={"photo": ("c.jpg", jpeg(), "image/jpeg")}
        )

    assert len(list(storage.root.iterdir())) == 1


async def test_vehicle_rules(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, storage: LocalStorage
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    first = await user_factory(Role.DRIVER)
    second = await user_factory(Role.DRIVER)
    venue_admin = await user_factory(Role.VENUE_ADMIN)
    await client.put(f"/api/v1/drivers/{first.id}/vehicle", headers=admin, json=CAR)

    taken = await client.put(
        f"/api/v1/drivers/{second.id}/vehicle", headers=admin, json={**CAR, "plate": "123ABC02"}
    )
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "plate_taken"
    five = await client.put(
        f"/api/v1/drivers/{second.id}/vehicle",
        headers=admin,
        json={**CAR, "plate": "1", "seats": 5},
    )
    assert five.json()["error"]["code"] == "invalid_seats"
    bad_plate = await client.put(
        f"/api/v1/drivers/{second.id}/vehicle", headers=admin, json={**CAR, "plate": "№1!"}
    )
    assert bad_plate.json()["error"]["code"] == "invalid_plate"
    not_driver = await client.put(
        f"/api/v1/drivers/{venue_admin.id}/vehicle", headers=admin, json=CAR
    )
    assert not_driver.json()["error"]["code"] == "not_a_driver"
    nobody = await client.get(
        "/api/v1/drivers/00000000-0000-0000-0000-000000000000/profile", headers=admin
    )
    assert nobody.status_code == 404
    no_car = await client.put(
        f"/api/v1/drivers/{second.id}/vehicle/photo",
        headers=admin,
        files={"photo": ("c.jpg", jpeg(), "image/jpeg")},
    )
    assert no_car.json()["error"]["code"] == "vehicle_required"
    not_photo = await client.put(
        f"/api/v1/drivers/{first.id}/vehicle/photo",
        headers=admin,
        files={"photo": ("c.jpg", b"text", "image/jpeg")},
    )
    assert not_photo.json()["error"]["code"] == "invalid_photo"

    same = await client.put(f"/api/v1/drivers/{first.id}/vehicle", headers=admin, json=CAR)
    assert same.status_code == 200
    recolor = await client.put(
        f"/api/v1/drivers/{first.id}/vehicle", headers=admin, json={**CAR, "color": "чёрный"}
    )
    assert recolor.json()["vehicle"]["color"] == "чёрный"


async def test_profile_validation_and_clearing(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, venue_factory: VenueFactory
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    venue = await venue_factory()
    base = f"/api/v1/drivers/{driver.id}/profile"

    far = await client.put(
        base,
        headers=admin,
        json={"home": {"point": {"lat": 51.1, "lon": 71.4}, "source": "map_pin"}},
    )
    assert far.json()["error"]["code"] == "point_outside_service_area"
    ghost = await client.put(
        base, headers=admin, json={"preferred_venue_ids": ["00000000-0000-0000-0000-000000000000"]}
    )
    assert ghost.json()["error"]["code"] == "venue_not_found"

    await client.put(
        base,
        headers=admin,
        json={
            "home": {**HOME, "source": "2gis_link", "link": "https://2gis.kz/x"},
            "preferred_venue_ids": [str(venue.id)],
            "notes": "не любит ТЦ",
        },
    )
    cleared = await client.put(base, headers=admin, json={})
    body = cleared.json()
    assert body["home"] is None and body["source_link"] is None
    assert body["preferred_venues"] == [] and body["notes"] is None


async def test_list_shows_who_lacks_data(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, storage: LocalStorage
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    ready = await user_factory(Role.DRIVER, full_name="Готовый Водитель")
    await user_factory(Role.DRIVER, full_name="Новый Водитель")
    await client.put(f"/api/v1/drivers/{ready.id}/profile", headers=admin, json={"home": HOME})
    await client.put(f"/api/v1/drivers/{ready.id}/vehicle", headers=admin, json=CAR)

    async def names(**params: object) -> list[str]:
        r = await client.get("/api/v1/drivers", headers=admin, params=params)
        return [d["full_name"] for d in r.json()["items"]]

    assert "Новый Водитель" in await names(complete="false")
    assert "Готовый Водитель" not in await names(complete="false")
    assert await names(complete="true", q="водитель") == ["Готовый Водитель"]
    assert await names(q="123 abc") == ["Готовый Водитель"]
    assert await names(q=ready.phone) == ["Готовый Водитель"]


async def test_permissions(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, storage: LocalStorage
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    owner = await user_factory(Role.DRIVER)
    car = await client.put(f"/api/v1/drivers/{owner.id}/vehicle", headers=admin, json=CAR)
    await client.put(
        f"/api/v1/drivers/{owner.id}/vehicle/photo",
        headers=admin,
        files={"photo": ("c.jpg", jpeg((50, 50)), "image/jpeg")},
    )
    photo_url = f"/api/v1/vehicles/{car.json()['vehicle']['id']}/photo"
    _, other_driver = await login_as(Role.DRIVER)
    _, venue_admin = await login_as(Role.VENUE_ADMIN)

    assert (await client.get(photo_url, headers=admin)).status_code == 200
    assert (await client.get(photo_url, headers=other_driver)).status_code == 404
    assert (await client.get(photo_url, headers=venue_admin)).status_code == 404
    assert (await client.get(photo_url)).status_code == 401
    for headers in (other_driver, venue_admin):
        assert (await client.get("/api/v1/drivers", headers=headers)).status_code == 403
        r = await client.put(f"/api/v1/drivers/{owner.id}/vehicle", headers=headers, json=CAR)
        assert r.status_code == 403
    assert (await client.get("/api/v1/me/driver-profile", headers=venue_admin)).status_code == 403


async def test_driver_sets_own_home_and_car_photo(
    client: AsyncClient,
    login_as: LoginAs,
    user_factory: UserFactory,
    storage: LocalStorage,
    db: AsyncSession,
) -> None:
    _, admin = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    me = bearer(await login(client, driver.phone))
    files = {"photo": ("car.jpg", jpeg(), "image/jpeg")}

    no_car = await client.put("/api/v1/me/vehicle/photo", headers=me, files=files)
    assert no_car.status_code == 409  # машину заводит админ
    await client.put(f"/api/v1/drivers/{driver.id}/vehicle", headers=admin, json=CAR)
    photo = await client.put("/api/v1/me/vehicle/photo", headers=me, files=files)
    assert photo.status_code == 200 and photo.json()["vehicle"]["has_photo"] is True

    home = {"point": {"lat": 43.25, "lon": 76.94}, "source": "address"}
    r = await client.put(
        "/api/v1/me/home", headers=me, json={"home": home, "home_note": "3 подъезд"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["home"] == home["point"] and r.json()["home_note"] == "3 подъезд"
    far = {"point": {"lat": 51.1, "lon": 71.4}, "source": "map_pin"}  # Астана — не наш город
    assert (await client.put("/api/v1/me/home", headers=me, json={"home": far})).status_code == 422
    assert (
        await client.put("/api/v1/me/home", headers=admin, json={"home": home})
    ).status_code == 403

    actions = set(
        await db.scalars(select(AuditEvent.action).where(AuditEvent.actor_user_id == driver.id))
    )
    assert {"vehicle.photo_updated", "driver.home_updated"} <= actions
