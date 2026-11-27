from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.identity.models import Role
from tests.conftest import DEFAULT_PASSWORD, LoginAs, UserFactory, bearer, login

API = "/api/v1/users"


async def test_deactivation_cuts_access_immediately(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, admin_headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    driver_tokens = await login(client, driver.phone)
    assert (await client.get("/api/v1/me", headers=bearer(driver_tokens))).status_code == 200

    r = await client.post(f"{API}/{driver.id}/deactivate", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    # Тот же access-токен ещё не истёк, но пользователь уже заблокирован.
    assert (await client.get("/api/v1/me", headers=bearer(driver_tokens))).status_code == 401
    refresh = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": driver_tokens["refresh_token"]}
    )
    assert refresh.status_code == 401
    relogin = await client.post(
        "/api/v1/auth/login", json={"phone": driver.phone, "password": DEFAULT_PASSWORD}
    )
    assert relogin.status_code == 401


async def test_activation_restores_login(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, admin_headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER, is_active=False)

    r = await client.post(f"{API}/{driver.id}/activate", headers=admin_headers)

    assert r.json()["is_active"] is True
    await login(client, driver.phone)


async def test_repeated_deactivation_is_idempotent(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory, db: AsyncSession
) -> None:
    _, admin_headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)

    await client.post(f"{API}/{driver.id}/deactivate", headers=admin_headers)
    await client.post(f"{API}/{driver.id}/deactivate", headers=admin_headers)

    actions = (
        await db.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == str(driver.id)))
    ).all()
    assert actions.count("user.deactivated") == 1


async def test_reset_password_issues_new_temp_and_logs_out_everywhere(
    client: AsyncClient, login_as: LoginAs, user_factory: UserFactory
) -> None:
    _, admin_headers = await login_as(Role.COMPANY_ADMIN)
    driver = await user_factory(Role.DRIVER)
    old_session = await login(client, driver.phone)

    r = await client.post(f"{API}/{driver.id}/reset-password", headers=admin_headers)
    assert r.status_code == 200
    temp = r.json()["temp_password"]

    old_pw = await client.post(
        "/api/v1/auth/login", json={"phone": driver.phone, "password": DEFAULT_PASSWORD}
    )
    assert old_pw.status_code == 401
    refresh = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": old_session["refresh_token"]}
    )
    assert refresh.status_code == 401
    new_tokens = await login(client, driver.phone, temp)
    assert new_tokens["must_change_password"] is True


async def test_admin_cannot_reset_or_deactivate_self(
    client: AsyncClient, login_as: LoginAs
) -> None:
    admin, headers = await login_as(Role.COMPANY_ADMIN)

    for action in ("reset-password", "deactivate", "activate"):
        r = await client.post(f"{API}/{admin.id}/{action}", headers=headers)
        assert r.status_code == 400, action
        assert r.json()["error"]["code"] == "cannot_modify_self"


async def test_actions_on_missing_user_return_404(client: AsyncClient, login_as: LoginAs) -> None:
    _, headers = await login_as(Role.COMPANY_ADMIN)
    missing = "00000000-0000-0000-0000-000000000000"

    for action in ("reset-password", "deactivate", "activate"):
        r = await client.post(f"{API}/{missing}/{action}", headers=headers)
        assert r.status_code == 404, action
        assert r.json()["error"]["code"] == "user_not_found"


async def test_all_identity_events_are_audited_and_contain_no_secrets(
    client: AsyncClient, user_factory: UserFactory, db: AsyncSession
) -> None:
    """Полный сценарий модуля → в журнале есть все события и нет ни одного секрета."""
    admin = await user_factory(Role.COMPANY_ADMIN)
    secrets: list[str] = [DEFAULT_PASSWORD]
    await client.post("/api/v1/auth/login", json={"phone": admin.phone, "password": "wrong-1"})
    secrets.append("wrong-1")
    admin_tokens = await login(client, admin.phone)
    secrets += [admin_tokens["access_token"], admin_tokens["refresh_token"]]
    h = bearer(admin_tokens)

    created = (
        await client.post(
            API,
            headers=h,
            json={"phone": "+77021115566", "full_name": "Аудит Водитель", "role": "driver"},
        )
    ).json()
    driver_id = created["user"]["id"]
    secrets.append(created["temp_password"])

    driver_tokens = await login(client, "+77021115566", created["temp_password"])
    secrets += [driver_tokens["access_token"], driver_tokens["refresh_token"]]
    await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(driver_tokens),
        json={"current_password": created["temp_password"], "new_password": "Driver-pass-777"},
    )
    secrets.append("Driver-pass-777")
    await client.post("/api/v1/auth/logout", json={"refresh_token": driver_tokens["refresh_token"]})

    await client.patch(f"{API}/{driver_id}", headers=h, json={"full_name": "Аудит Переименован"})
    reset = (await client.post(f"{API}/{driver_id}/reset-password", headers=h)).json()
    secrets.append(reset["temp_password"])
    await client.post(f"{API}/{driver_id}/deactivate", headers=h)
    await client.post(f"{API}/{driver_id}/activate", headers=h)

    events = (await db.scalars(select(AuditEvent))).all()
    actions = {e.action for e in events}
    assert {
        "auth.login_failed",
        "auth.login_succeeded",
        "auth.logout",
        "auth.password_changed",
        "user.created",
        "user.updated",
        "user.password_reset",
        "user.deactivated",
        "user.activated",
    } <= actions

    dump = " ".join(f"{e.payload} {e.entity_id} {e.ip}" for e in events)
    for secret in secrets:
        assert secret not in dump
    assert "$argon2" not in dump

    updated = next(e for e in events if e.action == "user.updated")
    assert updated.payload == {"changes": {"full_name": ["Аудит Водитель", "Аудит Переименован"]}}
