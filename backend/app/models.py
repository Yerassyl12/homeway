"""Реестр моделей для Alembic: импортируйте сюда модели каждого нового модуля."""

from app.audit.models import AuditEvent
from app.core.db import Base
from app.identity.models import LoginAttempt, RefreshToken, User

__all__ = ["AuditEvent", "Base", "LoginAttempt", "RefreshToken", "User"]
