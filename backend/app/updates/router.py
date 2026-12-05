import json

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.errors import DomainError
from app.updates import service

router = APIRouter(tags=["updates"])
HEADERS = {
    "expo-protocol-version": "1",
    "expo-sfv-version": "0",
    "cache-control": "private, max-age=0",
}


@router.get("/updates/manifest")
async def manifest(
    request: Request,
    expo_platform: str = Header(),
    expo_runtime_version: str = Header(),
) -> Response:
    """Приложение спрашивает: есть ли новая версия экранов? Нет — 204, ничего не делать."""
    base = service.root(get_settings().updates_dir)
    release = service.latest(base, expo_runtime_version)
    body = None
    if release is not None and expo_platform in ("android", "ios"):
        api = str(request.base_url).rstrip("/") + "/api/v1"
        body = service.manifest(release, expo_platform, api)
    if body is None:
        return Response(status_code=204, headers=HEADERS)
    return Response(json.dumps(body), media_type="application/expo+json", headers=HEADERS)


@router.get("/updates/assets")
async def asset(runtime: str, release: str, path: str) -> FileResponse:
    base = service.root(get_settings().updates_dir)
    found = service.asset_file(base, runtime, release, path)
    if found is None:
        raise DomainError("not_found", "Файл не найден", status_code=404)
    return FileResponse(found)
