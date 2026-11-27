from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def test_health_reports_ok_when_db_reachable(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


async def test_postgis_is_available_in_test_db(db: AsyncSession) -> None:
    version = (await db.execute(text("SELECT postgis_version()"))).scalar_one()

    assert version.startswith("3.")


async def test_unknown_route_uses_unified_error_format(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
