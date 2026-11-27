from collections.abc import AsyncIterator

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import DomainError
from app.main import create_app


class _Payload(BaseModel):
    phone: str


def _app_with_test_routes() -> FastAPI:
    app = create_app()

    @app.get("/boom")
    async def boom() -> None:
        raise DomainError("cannot_do_that", "Так нельзя", status_code=409, details={"x": 1})

    @app.post("/echo")
    async def echo(payload: _Payload) -> _Payload:
        return payload

    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_domain_error_is_rendered_in_unified_format() -> None:
    async with await _client(_app_with_test_routes()) as client:
        response = await client.get("/boom")

    assert response.status_code == 409
    assert response.json() == {
        "error": {"code": "cannot_do_that", "message": "Так нельзя", "details": {"x": 1}}
    }


async def test_validation_error_lists_fields() -> None:
    async with await _client(_app_with_test_routes()) as client:
        response = await client.post("/echo", json={})

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"][0]["field"] == "phone"


async def test_health_reports_degraded_when_db_unreachable() -> None:
    class _BrokenSession:
        async def execute(self, *_: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    async def _broken_db() -> AsyncIterator[AsyncSession]:
        yield _BrokenSession()  # type: ignore[misc]

    app = create_app()
    app.dependency_overrides[get_db] = _broken_db
    async with await _client(app) as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "error"}
