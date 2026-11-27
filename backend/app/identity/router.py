from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import get_settings
from app.core.errors import DomainError
from app.identity import service
from app.identity.deps import AuthContext, DbSession, auth_allow_pending
from app.identity.models import User
from app.identity.schemas import ChangePasswordIn, LoginIn, RefreshIn, TokenOut, UserOut
from app.identity.tokens import IssuedTokens, unauthorized

router = APIRouter(tags=["auth"])

REFRESH_COOKIE = "hw_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _token_response(response: Response, user: User, tokens: IssuedTokens, *, web: bool) -> TokenOut:
    settings = get_settings()
    if web:
        response.set_cookie(
            REFRESH_COOKIE,
            tokens.refresh_token,
            max_age=settings.refresh_token_ttl_days * 24 * 3600,
            path=REFRESH_COOKIE_PATH,
            httponly=True,
            secure=settings.cookies_secure,
            samesite="strict",
        )
    return TokenOut(
        access_token=tokens.access_token,
        expires_in=settings.access_token_ttl_minutes * 60,
        refresh_token=None if web else tokens.refresh_token,
        must_change_password=user.must_change_password,
        user=UserOut.model_validate(user),
    )


def _raw_refresh_token(request: Request, body: RefreshIn | None) -> tuple[str, bool]:
    """Токен из тела (мобильное приложение) или из cookie (веб). Возвращает (токен, это_веб)."""
    if body is not None and body.refresh_token:
        return body.refresh_token, False
    cookie = request.cookies.get(REFRESH_COOKIE)
    if cookie:
        return cookie, True
    raise unauthorized()


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> TokenOut:
    user, tokens = await service.login(
        db, phone=body.phone, password=body.password, ip=client_ip(request), device=body.device
    )
    return _token_response(response, user, tokens, web=body.client == "web")


@router.post("/auth/refresh")
async def refresh(
    request: Request, response: Response, db: DbSession, body: RefreshIn | None = None
) -> TokenOut:
    raw, web = _raw_refresh_token(request, body)
    user, tokens = await service.refresh(db, raw_token=raw, ip=client_ip(request))
    return _token_response(response, user, tokens, web=web)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, db: DbSession, body: RefreshIn | None = None
) -> None:
    try:
        raw, _ = _raw_refresh_token(request, body)
    except DomainError:
        raw = ""  # выход без токена просто ничего не делает
    if raw:
        await service.logout(db, raw_token=raw, ip=client_ip(request))
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


@router.post("/auth/change-password")
async def change_password(
    body: ChangePasswordIn,
    request: Request,
    db: DbSession,
    ctx: Annotated[AuthContext, Depends(auth_allow_pending)],
) -> UserOut:
    user = await service.change_password(
        db,
        user=ctx.user,
        session_id=ctx.session_id,
        current_password=body.current_password,
        new_password=body.new_password,
        ip=client_ip(request),
    )
    return UserOut.model_validate(user)


@router.get("/me")
async def me(ctx: Annotated[AuthContext, Depends(auth_allow_pending)]) -> UserOut:
    return UserOut.model_validate(ctx.user)
