from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.audit.service import record_event, sanitize
from app.identity.models import Role
from tests.conftest import FakeClock, LoginAs, UserFactory


def test_sanitize_removes_secret_keys_recursively() -> None:
    payload = {
        "phone": "+77011234567",
        "password": "x",
        "new_password": "y",
        "refresh_token": "z",
        "password_hash": "h",
        "nested": {"Access_Token": "t", "ok": 1, "list": [{"secret": "s", "keep": 2}]},
    }

    assert sanitize(payload) == {
        "phone": "+77011234567",
        "nested": {"ok": 1, "list": [{"keep": 2}]},
    }


async def test_record_event_stores_actor_and_sanitized_payload(
    db: AsyncSession, user_factory: UserFactory
) -> None:
    admin = await user_factory(Role.COMPANY_ADMIN)

    event = await record_event(
        db,
        actor=admin,
        action="user.created",
        entity_type="user",
        entity_id="42",
        payload={"role": "driver", "temp_password": "abc"},
        ip="10.0.0.1",
    )

    assert event.actor_user_id == admin.id
    assert event.actor_role == "company_admin"
    assert event.payload == {"role": "driver"}
    assert event.ip == "10.0.0.1"


async def test_event_in_rolled_back_transaction_is_not_saved(db: AsyncSession) -> None:
    before = await db.scalar(select(func.count()).select_from(AuditEvent))
    nested = await db.begin_nested()
    await record_event(db, actor=None, action="test.rolled_back")
    await nested.rollback()

    after = await db.scalar(select(func.count()).select_from(AuditEvent))
    assert after == before


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_events SET action = 'hacked'", "DELETE FROM audit_events"],
)
async def test_audit_events_cannot_be_modified_or_deleted(db: AsyncSession, statement: str) -> None:
    await record_event(db, actor=None, action="test.immutable")
    nested = await db.begin_nested()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text(statement))
    await nested.rollback()


async def test_list_requires_company_admin(client: AsyncClient, login_as: LoginAs) -> None:
    assert (await client.get("/api/v1/audit-events")).status_code == 401
    for role in (Role.DRIVER, Role.VENUE_ADMIN):
        _, headers = await login_as(role)
        response = await client.get("/api/v1/audit-events", headers=headers)
        assert response.status_code == 403


async def test_list_filters_paginates_and_returns_utc(
    client: AsyncClient, db: AsyncSession, login_as: LoginAs, clock: FakeClock
) -> None:
    admin, headers = await login_as(Role.COMPANY_ADMIN)
    start = clock.now
    for i in range(3):
        clock.advance(minutes=1)
        await record_event(
            db, actor=admin, action="test.page", entity_type="thing", entity_id=str(i)
        )
    clock.advance(minutes=1)
    await record_event(db, actor=None, action="test.other")

    page1 = (
        await client.get(
            "/api/v1/audit-events", headers=headers, params={"action": "test.page", "limit": 2}
        )
    ).json()
    assert [e["entity_id"] for e in page1["items"]] == ["2", "1"]
    assert page1["items"][0]["actor_name"] == admin.full_name
    assert page1["next_before_id"] is not None

    page2 = (
        await client.get(
            "/api/v1/audit-events",
            headers=headers,
            params={"action": "test.page", "limit": 2, "before_id": page1["next_before_id"]},
        )
    ).json()
    assert [e["entity_id"] for e in page2["items"]] == ["0"]
    assert page2["next_before_id"] is None

    occurred = datetime.fromisoformat(page1["items"][0]["occurred_at"])
    assert occurred.utcoffset() == timedelta(0)

    by_entity = (
        await client.get(
            "/api/v1/audit-events",
            headers=headers,
            params={"entity_type": "thing", "entity_id": "1"},
        )
    ).json()
    assert [e["entity_id"] for e in by_entity["items"]] == ["1"]

    by_actor = (
        await client.get(
            "/api/v1/audit-events",
            headers=headers,
            params={"actor": str(admin.id), "action": "test.page"},
        )
    ).json()
    assert len(by_actor["items"]) == 3

    window = (
        await client.get(
            "/api/v1/audit-events",
            headers=headers,
            params={
                "from": (start + timedelta(seconds=90)).isoformat(),
                "to": (start + timedelta(seconds=150)).isoformat(),
            },
        )
    ).json()
    assert [e["entity_id"] for e in window["items"]] == ["1"]
