import pytest
from httpx import AsyncClient

from app.identity.models import Role
from tests.conftest import LoginAs, UserFactory, bearer, login

API = "/api/v1/users"


async def test_admin_creates_user_who_must_change_temp_password(
    client: AsyncClient, login_as: LoginAs
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)

    r = await client.post(
        API,
        headers=headers,
        json={"phone": "8 702 111 22 33", "full_name": "  Ерлан Водитель ", "role": "driver"},
    )

    assert r.status_code == 201
    body = r.json()
    assert body["user"]["phone"] == "+77021112233"
    assert body["user"]["full_name"] == "Ерлан Водитель"
    assert body["user"]["must_change_password"] is True
    tokens = await login(client, "+77021112233", body["temp_password"])
    assert tokens["must_change_password"] is True


async def test_create_validation_errors(client: AsyncClient, login_as: LoginAs) -> None:
    admin, headers = await login_as(Role.COMPANY_ADMIN)

    dup = await client.post(
        API, headers=headers, json={"phone": admin.phone, "full_name": "X", "role": "driver"}
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "phone_taken"

    bad_phone = await client.post(
        API, headers=headers, json={"phone": "123", "full_name": "X", "role": "driver"}
    )
    assert bad_phone.status_code == 422
    assert bad_phone.json()["error"]["code"] == "invalid_phone"

    bad_role = await client.post(
        API, headers=headers, json={"phone": "+77021112299", "full_name": "X", "role": "boss"}
    )
    assert bad_role.status_code == 422


async def test_list_search_filters_and_pagination(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN, full_name="Админ Главный")
    await user_factory(Role.DRIVER, full_name="Асхат Сулейменов", phone="+77071234567")
    await user_factory(Role.DRIVER, full_name="Бауыржан Ахметов", is_active=False)
    await user_factory(Role.VENUE_ADMIN, full_name="Динара Кафе")

    async def names(**params: object) -> list[str]:
        r = await client.get(API, headers=headers, params=params)
        assert r.status_code == 200
        return [u["full_name"] for u in r.json()["items"]]

    assert await names(q="сулейм") == ["Асхат Сулейменов"]
    assert await names(q="8 707 123 45 67") == ["Асхат Сулейменов"]
    assert await names(q="707123") == ["Асхат Сулейменов"]
    assert await names(role="driver") == ["Асхат Сулейменов", "Бауыржан Ахметов"]
    assert await names(role="driver", active="false") == ["Бауыржан Ахметов"]
    assert await names(q="Ж%_") == []  # % и _ ищутся как символы, а не шаблон

    page = (await client.get(API, headers=headers, params={"limit": 2, "offset": 1})).json()
    assert page["total"] == 4
    assert len(page["items"]) == 2


async def test_update_name_and_phone(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    other = await user_factory(Role.DRIVER)

    r = await client.patch(
        f"{API}/{driver.id}",
        headers=headers,
        json={"full_name": "Новое Имя", "phone": "8 700 555 66 77"},
    )
    assert r.status_code == 200
    assert r.json()["full_name"] == "Новое Имя"
    assert r.json()["phone"] == "+77005556677"

    dup = await client.patch(f"{API}/{driver.id}", headers=headers, json={"phone": other.phone})
    assert dup.status_code == 409

    blank = await client.patch(f"{API}/{driver.id}", headers=headers, json={"full_name": "  "})
    assert blank.status_code == 400
    assert blank.json()["error"]["code"] == "full_name_required"

    missing = await client.patch(
        f"{API}/00000000-0000-0000-0000-000000000000", headers=headers, json={"full_name": "X"}
    )
    assert missing.status_code == 404


async def test_update_with_no_changes_is_noop(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)

    r = await client.patch(
        f"{API}/{driver.id}",
        headers=headers,
        json={"full_name": driver.full_name, "phone": driver.phone},
    )

    assert r.status_code == 200


@pytest.mark.parametrize("role", [Role.DRIVER, Role.VENUE_ADMIN])
async def test_non_admin_roles_are_forbidden_everywhere(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, role: Role
) -> None:
    _, headers = await login_as(role)
    target = await user_factory()

    requests = [
        ("GET", API, None),
        ("POST", API, {"phone": "+77021119999", "full_name": "X", "role": "driver"}),
        ("PATCH", f"{API}/{target.id}", {"full_name": "X"}),
        ("POST", f"{API}/{target.id}/reset-password", None),
        ("POST", f"{API}/{target.id}/deactivate", None),
        ("POST", f"{API}/{target.id}/activate", None),
        ("GET", "/api/v1/audit-events", None),
    ]
    for method, url, body in requests:
        r = await client.request(method, url, headers=headers, json=body)
        assert r.status_code == 403, (method, url)
        assert r.json()["error"]["code"] == "forbidden"

        anon = await client.request(method, url, json=body)
        assert anon.status_code == 401, (method, url)


@pytest.mark.parametrize("role", list(Role))
async def test_every_role_can_see_own_profile(
    client: AsyncClient, login_as: LoginAs, role: Role
) -> None:
    user, headers = await login_as(role)

    me = await client.get("/api/v1/me", headers=headers)

    assert me.json()["role"] == role.value
    assert me.json()["id"] == str(user.id)


async def test_temp_password_is_not_returned_by_list(
    client: AsyncClient, login_as: LoginAs
) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    created = (
        await client.post(
            API,
            headers=headers,
            json={"phone": "+77021110000", "full_name": "Секретов", "role": "driver"},
        )
    ).json()

    listing = await client.get(API, headers=headers)

    assert created["temp_password"] not in listing.text
    assert "password_hash" not in listing.text
    assert "$argon2" not in listing.text


async def test_list_rejects_bad_params(client: AsyncClient, login_as: LoginAs) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    assert (await client.get(API, headers=headers, params={"limit": 0})).status_code == 422
    assert (await client.get(API, headers=headers, params={"limit": 999})).status_code == 422


async def test_new_user_can_complete_first_login(client: AsyncClient, login_as: LoginAs) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    created = (
        await client.post(
            API,
            headers=headers,
            json={"phone": "+77021113344", "full_name": "Новичок", "role": "venue_admin"},
        )
    ).json()

    tokens = await login(client, "+77021113344", created["temp_password"])
    r = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(tokens),
        json={"current_password": created["temp_password"], "new_password": "Venue-pass-123"},
    )

    assert r.status_code == 200
    assert r.json()["must_change_password"] is False
