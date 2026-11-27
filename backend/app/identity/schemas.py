import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.identity.models import Role


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    phone: str
    full_name: str
    role: Role
    is_active: bool
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


class LoginIn(BaseModel):
    phone: str = Field(max_length=32)
    password: str = Field(max_length=128)
    # mobile — refresh-токен в теле ответа; web — в httpOnly cookie.
    client: Literal["mobile", "web"] = "mobile"
    device: str | None = Field(default=None, max_length=100)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 — тип токена, не пароль
    expires_in: int
    refresh_token: str | None = None
    must_change_password: bool
    user: UserOut


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class CreateUserIn(BaseModel):
    phone: str = Field(max_length=32)
    full_name: str = Field(min_length=1, max_length=200)
    role: Role


class CreatedUserOut(BaseModel):
    user: UserOut
    temp_password: str


class UpdateUserIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=32)


class TempPasswordOut(BaseModel):
    temp_password: str


class UserListOut(BaseModel):
    items: list[UserOut]
    total: int
