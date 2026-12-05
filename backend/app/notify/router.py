from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.identity.deps import DbSession, current_user
from app.identity.models import User
from app.notify import service

router = APIRouter(tags=["notify"])
CurrentUser = Annotated[User, Depends(current_user)]


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, StringConstraints(min_length=10, max_length=512)]
    platform: Literal["android", "ios"]


@router.put("/me/push-token", status_code=204)
async def put_token(body: TokenIn, db: DbSession, user: CurrentUser) -> Response:
    """Телефон сообщает свой адрес для уведомлений (после входа и при смене)."""
    await service.save_token(db, user=user, token=body.token, platform=body.platform)
    return Response(status_code=204)


@router.post("/me/push-token/remove", status_code=204)
async def remove_token(body: TokenIn, db: DbSession, user: CurrentUser) -> Response:
    """Выход из аккаунта: этот телефон больше не получает уведомления этого человека."""
    await service.drop_token(db, user=user, token=body.token)
    return Response(status_code=204)
