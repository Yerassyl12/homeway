"""Реестр моделей для Alembic: импортируйте сюда модели каждого нового модуля."""

from app.core.db import Base
from app.identity.models import User

__all__ = ["Base", "User"]
